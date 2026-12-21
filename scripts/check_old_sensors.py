"""Do the retired OpenAQ sensors hold years of history? Samples the first week of November per year."""
from datetime import datetime, timezone

from ingestion.load_measurements import get

STATIONS = {"Anand Vihar": 235, "R K Puram": 17, "Rohini": 10831}   # OpenAQ location ids
YEARS = range(2016, 2025)


def hours(sensor_id, start, end):
    data = get(f"/sensors/{sensor_id}/hours", {
        "datetime_from": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "datetime_to": end.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "limit": 1000,
    })
    return len(data["results"])


for name, loc in STATIONS.items():
    sensors = [s["id"] for s in get(f"/locations/{loc}")["results"][0]["sensors"]
               if s["parameter"]["name"] == "pm25"]
    print(f"[{name}] PM2.5 hours found in the first week of November (max 168)")
    for sid in sensors:
        counts = {y: hours(sid, datetime(y, 11, 1, tzinfo=timezone.utc),
                           datetime(y, 11, 8, tzinfo=timezone.utc)) for y in YEARS}
        print(f"  sensor {sid}: " + "  ".join(f"{y}={n}" for y, n in counts.items()))