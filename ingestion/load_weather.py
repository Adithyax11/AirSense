"""Backfill + incremental load of hourly weather from Open-Meteo (idempotent)."""
from datetime import datetime, timedelta, timezone

import pandas as pd
import requests
import time
from sqlalchemy import text
from ingestion.bulk import upsert

from ingestion.db import get_engine

URL = "https://historical-forecast-api.open-meteo.com/v1/forecast"
DEFAULT_START = datetime(2024, 10, 1, tzinfo=timezone.utc).date()

HOURLY = [
    "temperature_2m", "relative_humidity_2m", "wind_speed_10m",
    "wind_direction_10m", "surface_pressure", "precipitation",
    "boundary_layer_height",
]
RENAME = {
    "temperature_2m": "temperature_c",
    "relative_humidity_2m": "humidity_pct",
    "wind_speed_10m": "wind_speed_ms",
    "wind_direction_10m": "wind_dir_deg",
    "surface_pressure": "pressure_hpa",
    "precipitation": "precipitation_mm",
    "boundary_layer_height": "boundary_layer_m",
    
}
WEATHER_COLS = [
    "station_id", "ts", "temperature_c", "humidity_pct", "wind_speed_ms",
    "wind_dir_deg", "pressure_hpa", "precipitation_mm", "boundary_layer_m", "source",
]

UPSERT = text("""
    INSERT INTO weather (station_id, ts, temperature_c, humidity_pct, wind_speed_ms,
                         wind_dir_deg, pressure_hpa, precipitation_mm, boundary_layer_m, source)
    VALUES (:station_id, :ts, :temperature_c, :humidity_pct, :wind_speed_ms,
            :wind_dir_deg, :pressure_hpa, :precipitation_mm, :boundary_layer_m, 'open-meteo')
    ON CONFLICT (station_id, ts) DO UPDATE SET
        temperature_c = EXCLUDED.temperature_c,
        humidity_pct = EXCLUDED.humidity_pct,
        wind_speed_ms = EXCLUDED.wind_speed_ms,
        wind_dir_deg = EXCLUDED.wind_dir_deg,
        pressure_hpa = EXCLUDED.pressure_hpa,
        precipitation_mm = EXCLUDED.precipitation_mm,
        boundary_layer_m = EXCLUDED.boundary_layer_m,
        ingested_at = now()
""")


def fetch(lat, lon, start, end, attempts=5):
    for attempt in range(1, attempts + 1):
        try:
            r = requests.get(URL, params={
                "latitude": lat, "longitude": lon,
                "start_date": start.isoformat(), "end_date": end.isoformat(),
                "hourly": ",".join(HOURLY),
                "wind_speed_unit": "ms",
                "timezone": "UTC",
            }, timeout=120)
        except requests.RequestException:
            time.sleep(5 * attempt)
            continue
        if r.status_code == 429 or r.status_code >= 500:
            time.sleep(10 * attempt)   # rate limited or server hiccup: back off, retry
            continue
        if r.status_code >= 400:
            raise RuntimeError(f"Open-Meteo {r.status_code}: {r.text[:300]}")
        break
    else:
        raise RuntimeError(f"Open-Meteo: gave up after {attempts} attempts")

    h = r.json()["hourly"]
    df = pd.DataFrame(h).rename(columns=RENAME)
    df["ts"] = pd.to_datetime(df["time"], utc=True)
    df = df.drop(columns=["time"])
    return df.dropna(subset=["temperature_c"])


def main():
    engine = get_engine()
    end = datetime.now(timezone.utc).date()
    total = 0

    with engine.begin() as conn:
        run_id = conn.execute(
            text("INSERT INTO ingestion_log (job) VALUES ('weather') RETURNING run_id")
        ).scalar()
        stations = conn.execute(
            text("SELECT station_id, name, latitude, longitude FROM stations "
                 "WHERE is_active ORDER BY station_id")
        ).fetchall()

    status, notes = "ok", []
    for station_id, name, lat, lon in stations:
        with engine.connect() as conn:
            last = conn.execute(
                text("SELECT max(ts) FROM weather WHERE station_id=:s"), {"s": station_id}
            ).scalar()
        start = (last.date() - timedelta(days=1)) if last else DEFAULT_START

        try:
            df = fetch(lat, lon, start, end)
        except Exception as e:
            notes.append(f"{name}: {e}")
            status = "partial"
            print(f"[{name}] FAILED: {e}")
            continue

        df["station_id"] = station_id
        df["source"] = "open-meteo"
        df = df.astype(object).where(df.notna(), None)
        rows = df.to_dict("records")
        if rows:
            with engine.begin() as conn:
                upsert(conn, "weather", WEATHER_COLS, rows,
                       ["station_id", "ts"], WEATHER_COLS[2:])
        total += len(rows)
        print(f"[{name}] {len(rows)} rows (from {start})")
        time.sleep(1)  # be polite: small pause between stations

    with engine.begin() as conn:
        conn.execute(
            text("UPDATE ingestion_log SET finished_at=now(), rows_upserted=:n, "
                 "status=:st, notes=:nt WHERE run_id=:id"),
            {"n": total, "st": status, "nt": "; ".join(notes) or None, "id": run_id},
        )
    print(f"Done. {total} rows, status={status}")


if __name__ == "__main__":
    main()