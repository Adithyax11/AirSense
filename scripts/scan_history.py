"""Screen every station for pre-2025 PM2.5 history: row counts in Nov and Jan, 2018-2022."""
import calendar
from datetime import datetime, timezone

from sqlalchemy import text

from ingestion.db import get_engine
from ingestion.load_measurements import get

YEARS = range(2018, 2023)
MONTHS = {"Nov": 11, "Jan": 1}


def rows_in_month(sensor_id, year, month):
    start = datetime(year, month, 1, tzinfo=timezone.utc)
    end = datetime(year, month, calendar.monthrange(year, month)[1], 23, 59, 59, tzinfo=timezone.utc)
    data = get(f"/sensors/{sensor_id}/hours", {
        "datetime_from": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "datetime_to": end.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "limit": 1000,
    })
    return len(data["results"])


with get_engine().connect() as conn:
    stations = conn.execute(text("select source_station_id, name from stations order by name")).fetchall()

print("rows per month (cap 1000):  e.g. Nov: 19=797 means Nov 2019 had 797 rows")
for loc_id, name in stations:
    sensors = [s["id"] for s in get(f"/locations/{loc_id}")["results"][0]["sensors"]
               if s["parameter"]["name"] == "pm25"]
    parts = []
    for label, month in MONTHS.items():
        cells = [f"{str(y)[2:]}={sum(rows_in_month(s, y, month) for s in sensors)}" for y in YEARS]
        parts.append(f"{label}: " + " ".join(cells))
    print(f"{name.split(',')[0]:<16}" + " | ".join(parts), flush=True)