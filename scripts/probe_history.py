"""Month-by-month coverage of every PM2.5 sensor at one OpenAQ location, 2016-2024.

Usage: python -m scripts.probe_history          (Anand Vihar, location 235)
       python -m scripts.probe_history 17       (another OpenAQ location id)
"""
import calendar
import sys
from datetime import datetime, timezone

from ingestion.load_measurements import get

LOCATION = int(sys.argv[1]) if len(sys.argv) > 1 else 235
YEARS = range(2016, 2025)


def month_rows(sensor_id, year, month):
    start = datetime(year, month, 1, tzinfo=timezone.utc)
    end = datetime(year, month, calendar.monthrange(year, month)[1], 23, 59, 59, tzinfo=timezone.utc)
    data = get(f"/sensors/{sensor_id}/hours", {
        "datetime_from": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "datetime_to": end.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "limit": 1000,
    })
    return data["results"]


loc = get(f"/locations/{LOCATION}")["results"][0]
sensors = [s["id"] for s in loc["sensors"] if s["parameter"]["name"] == "pm25"]
print(f"{loc['name']}: PM2.5 sensors {sensors}")

for sid in sensors:
    print(f"\nsensor {sid}: distinct hourly start times per month (a full month is 672-744)")
    print("year " + " ".join(f"{m:>4}" for m in range(1, 13)))
    example = None
    for y in YEARS:
        cells = []
        for m in range(1, 13):
            rows = month_rows(sid, y, m)
            cells.append(f"{len({r['period']['datetimeFrom']['utc'] for r in rows}):>4}")
            if rows and example is None:
                example = (y, m, rows)
        print(f"{y} " + " ".join(cells))
    if example:
        y, m, rows = example
        n_distinct = len({r["period"]["datetimeFrom"]["utc"] for r in rows})
        print(f"\nfirst month with data ({y}-{m:02d}): {len(rows)} rows, {n_distinct} distinct start times")
        for r in rows[:5]:
            print("  ", r["period"]["datetimeFrom"]["utc"], "->", r["period"]["datetimeTo"]["utc"], "value", r["value"])