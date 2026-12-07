"""Fast multi-row upsert helper (one INSERT per chunk instead of one per row)."""
from sqlalchemy import column, func, table
from sqlalchemy.dialects.postgresql import insert


def upsert(conn, table_name, columns, rows, conflict_cols, update_cols, chunk=1000):
    if not rows:
        return 0

    # keep the last row per key; Postgres rejects duplicate keys inside one statement
    unique = {tuple(r[c] for c in conflict_cols): r for r in rows}
    rows = list(unique.values())

    tbl = table(table_name, *[column(c) for c in columns], column("ingested_at"))
    for i in range(0, len(rows), chunk):
        stmt = insert(tbl).values(rows[i:i + chunk])
        stmt = stmt.on_conflict_do_update(
            index_elements=conflict_cols,
            set_={
                **{c: stmt.excluded[c] for c in update_cols},
                "ingested_at": func.now(),
            },
        )
        conn.execute(stmt)
    return len(rows)