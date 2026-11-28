"""Load stations from stations_seed.csv into the stations table (idempotent)."""
from pathlib import Path

import pandas as pd
from sqlalchemy import text

from ingestion.db import get_engine

SEED = Path(__file__).parent / "stations_seed.csv"

UPSERT = text("""
    INSERT INTO stations (source, source_station_id, name, city, latitude, longitude)
    VALUES (:source, :source_station_id, :name, :city, :latitude, :longitude)
    ON CONFLICT (source, source_station_id) DO UPDATE SET
        name      = EXCLUDED.name,
        city      = EXCLUDED.city,
        latitude  = EXCLUDED.latitude,
        longitude = EXCLUDED.longitude
""")

REQUIRED = ["source", "source_station_id", "name", "latitude", "longitude"]


def main():
    df = pd.read_csv(SEED, dtype={"source_station_id": str})
    missing = df[df[REQUIRED].isna().any(axis=1)]
    if not missing.empty:
        raise SystemExit(f"Rows missing required fields:\n{missing}")

    df = df.astype(object).where(df.notna(), None)  # NaN -> None (SQL NULL)
    rows = df.to_dict("records")

    with get_engine().begin() as conn:  # one transaction, auto-commit
        conn.execute(UPSERT, rows)

    print(f"Upserted {len(rows)} stations.")


if __name__ == "__main__":
    main()