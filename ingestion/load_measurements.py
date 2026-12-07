"""Backfill + incremental load of hourly measurements from OpenAQ v3 (idempotent).

Usage:
    python -m ingestion.load_measurements          # resume from latest stored ts
    python -m ingestion.load_measurements --full   # re-scan every sensor from DEFAULT_START
"""
import sys
import time
from datetime import datetime, timedelta, timezone
from ingestion.bulk import upsert

import requests
from sqlalchemy import text

from ingestion import config
from ingestion.db import get_engine

BASE = "https://api.openaq.org/v3"
HEADERS = {"X-API-Key": config.OPENAQ_API_KEY}
PARAMETERS = {"pm25", "no2"}
DEFAULT_START = datetime(2024, 10, 1, tzinfo=timezone.utc)
WINDOW = timedelta(days=60)   # small windows = shallow pages = no timeouts
PAGE_LIMIT = 1000
SLEEP = 1.1                   # stays under ~60 req/min
MEAS_COLS = ["station_id", "parameter", "ts", "value", "unit"]
FULL = "--full" in sys.argv

UPSERT = text("""
    INSERT INTO measurements (station_id, parameter, ts, value, unit)
    VALUES (:station_id, :parameter, :ts, :value, :unit)
    ON CONFLICT (station_id, parameter, ts) DO UPDATE SET
        value = EXCLUDED.value,
        unit = EXCLUDED.unit,
        ingested_at = now()
""")


def get(path, params=None, attempts=6):
    """GET with rate-limit sleep; retries on 408 / 429 / 5xx / network errors."""
    for attempt in range(1, attempts + 1):
        try:
            r = requests.get(f"{BASE}{path}", headers=HEADERS, params=params, timeout=60)
        except requests.RequestException as e:
            print(f"  network error ({e}), retry {attempt}/{attempts}")
            time.sleep(5 * attempt)
            continue
        if r.status_code == 429:
            wait = int(r.headers.get("Retry-After", 60))
            print(f"  rate limited, sleeping {wait}s")
            time.sleep(wait)
            continue
        if r.status_code == 408 or r.status_code >= 500:
            print(f"  HTTP {r.status_code}, retry {attempt}/{attempts}")
            time.sleep(5 * attempt)
            continue
        r.raise_for_status()
        time.sleep(SLEEP)
        return r.json()
    raise RuntimeError(f"Failed after {attempts} attempts: {path}")


def get_sensors(location_id):
    """Return {parameter: [sensor_ids]}. A station can list several sensors per
    parameter (retired ones + the current one), so we keep them all."""
    data = get(f"/locations/{location_id}")
    out = {}
    for s in data["results"][0].get("sensors", []):
        name = s["parameter"]["name"]
        if name in PARAMETERS:
            out.setdefault(name, []).append(s["id"])
    return out


def latest_ts(conn, station_id, parameter):
    return conn.execute(
        text("SELECT max(ts) FROM measurements WHERE station_id=:s AND parameter=:p"),
        {"s": station_id, "p": parameter},
    ).scalar()


def fetch_hours(sensor_id, start, end):
    """Page through /sensors/{id}/hours for one (short) window."""
    rows, page = [], 1
    while True:
        data = get(f"/sensors/{sensor_id}/hours", {
            "datetime_from": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "datetime_to": end.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "limit": PAGE_LIMIT,
            "page": page,
        })
        results = data["results"]
        rows.extend(results)
        if len(results) < PAGE_LIMIT:
            return rows
        page += 1


def to_rows(results, station_id, parameter):
    batch = []
    for r in results:
        try:
            ts = datetime.fromisoformat(
                r["period"]["datetimeFrom"]["utc"].replace("Z", "+00:00"))
            batch.append({
                "station_id": station_id,
                "parameter": parameter,
                "ts": ts,
                "value": r["value"],
                "unit": r["parameter"].get("units"),
            })
        except (KeyError, TypeError):
            continue  # skip malformed row, don't crash the run
    return batch


def main():
    if not config.OPENAQ_API_KEY:
        raise SystemExit("OPENAQ_API_KEY not set")

    engine = get_engine()
    end = datetime.now(timezone.utc)
    total = 0
    print(f"Mode: {'FULL rescan' if FULL else 'incremental'}")

    with engine.begin() as conn:
        run_id = conn.execute(
            text("INSERT INTO ingestion_log (job) VALUES ('measurements') RETURNING run_id")
        ).scalar()
        stations = conn.execute(
            text("SELECT station_id, source_station_id, name FROM stations "
                 "WHERE source='openaq' AND is_active ORDER BY station_id")
        ).fetchall()

    status, notes = "ok", []
    for station_id, source_id, name in stations:
        print(f"[{name}]")
        try:
            sensors = get_sensors(source_id)
        except Exception as e:
            notes.append(f"{name}: sensor lookup failed ({e})")
            status = "partial"
            continue

        for parameter, sensor_ids in sensors.items():
            with engine.connect() as conn:
                last = latest_ts(conn, station_id, parameter)

            for sensor_id in sensor_ids:
                cursor = DEFAULT_START if (FULL or not last) else last
                count = 0

                while cursor < end:
                    window_end = min(cursor + WINDOW, end)
                    try:
                        results = fetch_hours(sensor_id, cursor, window_end)
                    except Exception as e:
                        notes.append(
                            f"{name}/{parameter}/sensor {sensor_id} at {cursor.date()}: {e}")
                        status = "partial"
                        break  # keep what's saved; rerun to retry this sensor

                    batch = to_rows(results, station_id, parameter)
                    if batch:
                        with engine.begin() as conn:
                            upsert(conn, "measurements", MEAS_COLS, batch,
                                   ["station_id", "parameter", "ts"], ["value", "unit"])
                    count += len(batch)
                    cursor = window_end

                total += count
                print(f"  {parameter} (sensor {sensor_id}): {count} rows")

    with engine.begin() as conn:
        conn.execute(
            text("UPDATE ingestion_log SET finished_at=now(), rows_upserted=:n, "
                 "status=:st, notes=:nt WHERE run_id=:id"),
            {"n": total, "st": status, "nt": "; ".join(notes) or None, "id": run_id},
        )
    print(f"Done. {total} rows, status={status}")
    if notes:
        print("Problems:\n  " + "\n  ".join(notes))


if __name__ == "__main__":
    sys.exit(main())