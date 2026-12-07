"""Copy measurements + weather from local Docker Postgres to the DB in DATABASE_URL."""
import os

from sqlalchemy import create_engine, text

from ingestion import config
from ingestion.bulk import upsert
from ingestion.db import get_engine

LOCAL_URL = (
    f"postgresql+pg8000://{config.PG['user']}:{config.PG['password']}"
    f"@{config.PG['host']}:{config.PG['port']}/{config.PG['db']}"
)

MEAS_COLS = ["station_id", "parameter", "ts", "value", "unit"]
WEATHER_COLS = [
    "station_id", "ts", "temperature_c", "humidity_pct", "wind_speed_ms",
    "wind_dir_deg", "pressure_hpa", "precipitation_mm", "boundary_layer_m", "source",
]
TABLES = (
    ("measurements", MEAS_COLS, ["station_id", "parameter", "ts"]),
    ("weather", WEATHER_COLS, ["station_id", "ts"]),
)


def station_map(conn):
    """{source_station_id: station_id}"""
    return {
        r[0]: r[1]
        for r in conn.execute(text("select source_station_id, station_id from stations"))
    }


def main():
    if not os.getenv("DATABASE_URL"):
        raise SystemExit("DATABASE_URL not set - refusing to copy the local DB onto itself")

    src = create_engine(LOCAL_URL)   # local Docker, no SSL
    dst = get_engine()               # Neon, via DATABASE_URL + DB_SSL

    with src.connect() as s, dst.connect() as d:
        src_map, dst_map = station_map(s), station_map(d)

    missing = set(src_map) - set(dst_map)
    if missing:
        raise SystemExit(f"Stations missing on target (run load_stations first): {missing}")

    id_map = {src_map[k]: dst_map[k] for k in src_map}  # local id -> target id

    for local_id, target_id in id_map.items():
        for table_name, cols, keys in TABLES:
            with src.connect() as s:
                rows = s.execute(
                    text(f"select {', '.join(cols)} from {table_name} where station_id = :id"),
                    {"id": local_id},
                ).mappings().all()

            rows = [{**dict(r), "station_id": target_id} for r in rows]
            update_cols = [c for c in cols if c not in keys]

            with dst.begin() as d:
                n = upsert(d, table_name, cols, rows, keys, update_cols)
            print(f"station {local_id} -> {target_id}  {table_name}: {n} rows")

    print("Done.")


if __name__ == "__main__":
    main()