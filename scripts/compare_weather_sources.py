"""Compare stored (historical-forecast) 2025 weather with the ERA5 archive for the same hours."""
import pandas as pd
import requests
from sqlalchemy import text

from ingestion.db import get_engine
from ingestion.load_weather import RENAME

STATION = "Rohini"
ARCHIVE = "https://archive-api.open-meteo.com/v1/archive"
API_VARS = ["temperature_2m", "relative_humidity_2m", "wind_speed_10m",
            "wind_direction_10m", "surface_pressure", "precipitation"]
COLS = [RENAME[v] for v in API_VARS]

with get_engine().connect() as conn:
    print(pd.read_sql(text(
        "select source, count(*) as n, count(boundary_layer_m) as blh_rows, "
        "min(ts)::date as first, max(ts)::date as last from weather group by source"), conn))
    sid, lat, lon = conn.execute(
        text("select station_id, latitude, longitude from stations where name like :n"),
        {"n": STATION + "%"}).fetchone()
    stored = pd.read_sql(text(
        f"select ts, {', '.join(COLS)} from weather "
        "where station_id = :s and ts >= '2025-01-01' and ts < '2026-01-01'"), conn, params={"s": sid})

r = requests.get(ARCHIVE, params={
    "latitude": lat, "longitude": lon, "start_date": "2025-01-01", "end_date": "2025-12-31",
    "hourly": ",".join(API_VARS), "wind_speed_unit": "ms", "timezone": "UTC"}, timeout=120)
r.raise_for_status()
arch = pd.DataFrame(r.json()["hourly"]).rename(columns=RENAME)
arch["ts"] = pd.to_datetime(arch["time"], utc=True)
stored["ts"] = pd.to_datetime(stored["ts"], utc=True)
both = stored.merge(arch.drop(columns="time"), on="ts", suffixes=("_stored", "_era5")).dropna()

rows = []
for c in COLS:
    a, b = both[f"{c}_stored"].astype(float), both[f"{c}_era5"].astype(float)
    rows.append({"variable": c, "mean_stored": a.mean(), "mean_era5": b.mean(),
                 "mean_abs_diff": (a - b).abs().mean(), "corr": a.corr(b)})
print(f"\n{STATION}, 2025, {len(both):,} overlapping hours")
print(pd.DataFrame(rows).round(2).to_string(index=False))

t = requests.get(ARCHIVE, params={"latitude": lat, "longitude": lon, "start_date": "2025-01-01",
                                  "end_date": "2025-01-02", "hourly": "boundary_layer_height",
                                  "timezone": "UTC"}, timeout=60)
print(f"\narchive request for boundary_layer_height: HTTP {t.status_code}")