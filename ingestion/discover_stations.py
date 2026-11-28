"""Find PM2.5 stations in Delhi-NCR via OpenAQ v3 and write a candidates CSV."""
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import requests

from ingestion import config

URL = "https://api.openaq.org/v3/locations"
BBOX = "76.8,28.3,77.7,29.0"          # min_lon,min_lat,max_lon,max_lat
PM25_PARAMETER_ID = 2
HISTORY_BEFORE = datetime(2025, 1, 1, tzinfo=timezone.utc)
ACTIVE_SINCE = datetime.now(timezone.utc) - timedelta(days=30)
OUT = Path(__file__).parent / "stations_candidates.csv"


def parse_utc(obj):
    """OpenAQ gives {'utc': '...Z', 'local': '...'} or None."""
    if not obj or not obj.get("utc"):
        return None
    return datetime.fromisoformat(obj["utc"].replace("Z", "+00:00"))


def main():
    r = requests.get(
        URL,
        headers={"X-API-Key": config.OPENAQ_API_KEY},
        params={"bbox": BBOX, "parameters_id": PM25_PARAMETER_ID, "limit": 1000},
        timeout=30,
    )
    r.raise_for_status()
    results = r.json()["results"]
    print(f"API returned {len(results)} locations in the box")

    rows = []
    for loc in results:
        first = parse_utc(loc.get("datetimeFirst"))
        last = parse_utc(loc.get("datetimeLast"))
        if not first or not last:
            continue
        if first > HISTORY_BEFORE or last < ACTIVE_SINCE:
            continue
        rows.append({
            "source": "openaq",
            "source_station_id": loc["id"],
            "name": loc["name"],
            "city": loc.get("locality") or "",
            "latitude": loc["coordinates"]["latitude"],
            "longitude": loc["coordinates"]["longitude"],
            "first_data": first.date(),
            "last_data": last.date(),
            "provider": (loc.get("provider") or {}).get("name", ""),
        })

    df = pd.DataFrame(rows).sort_values("name")
    df.to_csv(OUT, index=False)
    print(f"{len(df)} candidates kept -> {OUT}")
    print(df[["source_station_id", "name", "first_data", "last_data"]].to_string(index=False))


if __name__ == "__main__":
    main()