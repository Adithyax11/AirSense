"""One-off backfill of older PM2.5 history (2018-2022) into the LOCAL database.

Resumable: finished (sensor, window) pairs are recorded in data/backfill_pm25_done.txt.
Run with no DATABASE_URL set.
"""
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import text

from ingestion.bulk import upsert
from ingestion.db import get_engine
from ingestion.load_measurements import MEAS_COLS, fetch_hours, get_sensors, to_rows

START = datetime(2018, 1, 1, tzinfo=timezone.utc)
END = datetime(2023, 1, 1, tzinfo=timezone.utc)
WINDOW = timedelta(days=60)
DONE = Path(__file__).resolve().parent.parent / "data" / "backfill_pm25_done.txt"


def main():
    DONE.parent.mkdir(exist_ok=True)
    done = set(DONE.read_text().splitlines()) if DONE.exists() else set()
    engine = get_engine()
    with engine.connect() as conn:
        stations = conn.execute(text(
            "select station_id, source_station_id, name from stations "
            "where source='openaq' order by station_id")).fetchall()

    total = 0
    for station_id, loc_id, name in stations:
        n_station = 0
        for sensor_id in get_sensors(loc_id).get("pm25", []):
            cursor = START
            while cursor < END:
                window_end = min(cursor + WINDOW, END)
                key = f"{sensor_id}|{cursor.date()}"
                if key not in done:
                    batch = to_rows(fetch_hours(sensor_id, cursor, window_end), station_id, "pm25")
                    if batch:
                        with engine.begin() as conn:
                            upsert(conn, "measurements", MEAS_COLS, batch,
                                   ["station_id", "parameter", "ts"], ["value", "unit"])
                    n_station += len(batch)
                    with DONE.open("a") as f:
                        f.write(key + "\n")
                cursor = window_end
        total += n_station
        print(f"[{name}] {n_station:,} rows", flush=True)
    print(f"Done. {total:,} rows")


if __name__ == "__main__":
    main()