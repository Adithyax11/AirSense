"""One-off backfill of older hourly weather (2018-2022) from Open-Meteo's ERA5 archive, LOCAL db."""
import time

import pandas as pd
import requests
from sqlalchemy import text

from ingestion.bulk import upsert
from ingestion.db import get_engine
from ingestion.load_weather import HOURLY, RENAME, WEATHER_COLS

URL = "https://archive-api.open-meteo.com/v1/archive"
YEARS = range(2018, 2023)


def request(lat, lon, year, variables, attempts=5):
    for attempt in range(1, attempts + 1):
        try:
            r = requests.get(URL, params={
                "latitude": lat, "longitude": lon,
                "start_date": f"{year}-01-01", "end_date": f"{year}-12-31",
                "hourly": ",".join(variables), "wind_speed_unit": "ms", "timezone": "UTC",
            }, timeout=120)
        except requests.RequestException:
            time.sleep(5 * attempt)
            continue
        if r.status_code == 429 or r.status_code >= 500:
            time.sleep(10 * attempt)
            continue
        return r
    raise RuntimeError(f"gave up on {lat},{lon} {year}")


def fetch_year(lat, lon, year):
    r = request(lat, lon, year, HOURLY)
    if r.status_code == 400:   # a variable isn't offered by the archive: retry without boundary layer height
        print("    archive rejected the request, retrying without boundary_layer_height")
        r = request(lat, lon, year, [v for v in HOURLY if v != "boundary_layer_height"])
    if r.status_code >= 400:
        raise RuntimeError(f"Open-Meteo {r.status_code}: {r.text[:300]}")

    df = pd.DataFrame(r.json()["hourly"]).rename(columns=RENAME)
    df["ts"] = pd.to_datetime(df["time"], utc=True)
    df = df.drop(columns=["time"]).dropna(subset=["temperature_c"])
    if "boundary_layer_m" not in df.columns:
        df["boundary_layer_m"] = None
    df["source"] = "open-meteo-archive"
    return df


def main():
    engine = get_engine()
    with engine.connect() as conn:
        stations = conn.execute(text(
            "select station_id, name, latitude, longitude from stations order by station_id")).fetchall()

    for station_id, name, lat, lon in stations:
        n = 0
        for year in YEARS:
            df = fetch_year(lat, lon, year)
            df["station_id"] = station_id
            df = df.astype(object).where(df.notna(), None)
            with engine.begin() as conn:
                upsert(conn, "weather", WEATHER_COLS, df.to_dict("records"),
                       ["station_id", "ts"], WEATHER_COLS[2:])
            n += len(df)
            time.sleep(1)
        print(f"[{name}] {n:,} rows", flush=True)


if __name__ == "__main__":
    main()