"""Apply sql/001_schema.sql to whatever database DATABASE_URL points at."""
from pathlib import Path

from ingestion.db import get_engine

SCHEMA = Path(__file__).resolve().parent.parent / "sql" / "001_schema.sql"


def main():
    sql = SCHEMA.read_text(encoding="utf-8")
    statements = [s.strip() for s in sql.split(";")]
    # drop chunks that are empty or contain only comment lines
    statements = [
        s for s in statements
        if any(line.strip() and not line.strip().startswith("--") for line in s.splitlines())
    ]

    with get_engine().begin() as conn:  # single transaction
        for stmt in statements:
            conn.exec_driver_sql(stmt)

    print(f"Applied {len(statements)} statements from {SCHEMA.name}")


if __name__ == "__main__":
    main()