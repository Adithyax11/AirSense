"""Print a quick summary of what's in the database."""
from sqlalchemy import text

from ingestion.db import get_engine

QUERIES = {
    "stations": "select count(*) as n from stations",
    "measurements by parameter": (
        "select parameter, count(*) as n, min(ts) as first_ts, max(ts) as last_ts "
        "from measurements group by parameter order by parameter"
    ),
    "weather": "select count(*) as n, min(ts) as first_ts, max(ts) as last_ts, "
               "count(boundary_layer_m) as blh_rows from weather",
    "recent ingestion runs": (
        "select run_id, job, status, rows_upserted, started_at, left(notes, 300) as notes "
        "from ingestion_log order by run_id desc limit 5"
    ),
}


def main():
    with get_engine().connect() as conn:
        for title, sql in QUERIES.items():
            print(f"\n== {title}")
            result = conn.execute(text(sql))
            cols = list(result.keys())
            rows = result.fetchall()
            if not rows:
                print("(empty)")
            for row in rows:
                print("  " + " | ".join(f"{c}={v}" for c, v in zip(cols, row)))


if __name__ == "__main__":
    main()