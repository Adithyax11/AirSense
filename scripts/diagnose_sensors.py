"""For each station: which sensors OpenAQ lists, and whether /hours returns data."""
from datetime import datetime, timedelta, timezone

from sqlalchemy import text

from ingestion.db import get_engine
from ingestion.load_measurements import get


def hours_count(sensor_id, start, end):
    data = get(f"/sensors/{sensor_id}/hours", {
        "datetime_from": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "datetime_to": end.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "limit": 1000,
    })
    return len(data["results"])


def main():
    now = datetime.now(timezone.utc)
    old_start = datetime(2024, 11, 1, tzinfo=timezone.utc)

    with get_engine().connect() as conn:
        stations = conn.execute(
            text("select source_station_id, name from stations order by station_id")
        ).fetchall()

    for source_id, name in stations:
        loc = get(f"/locations/{source_id}")["results"][0]
        sensors = loc.get("sensors", [])
        listed = sorted({s["parameter"]["name"] for s in sensors})
        print(f"[{name}] parameters listed: {listed}")
        for s in sensors:
            p = s["parameter"]["name"]
            if p not in ("pm25", "no2"):
                continue
            recent = hours_count(s["id"], now - timedelta(days=7), now)
            old = hours_count(s["id"], old_start, old_start + timedelta(days=7))
            print(f"  {p}: sensor {s['id']}  last 7d={recent} hrs  Nov-2024 week={old} hrs")


if __name__ == "__main__":
    main()