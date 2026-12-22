from pathlib import Path

import pandas as pd
from sqlalchemy import text

from ingestion.db import get_engine

schema = Path("sql/002_change_points.sql").read_text()

df = pd.read_csv("data/change_points.csv")
for col in ("date", "detected_on"):
    df[col] = pd.to_datetime(df[col]).dt.date
rows = df.astype(object).where(df.notna(), None).to_dict("records")

columns = ", ".join(df.columns)
values = ", ".join(f":{c}" for c in df.columns)

with get_engine().begin() as conn:
    conn.execute(text(schema))
    conn.execute(text("DELETE FROM change_points"))
    conn.execute(text(f"INSERT INTO change_points ({columns}) VALUES ({values})"), rows)

print(f"loaded {len(rows)} rows")