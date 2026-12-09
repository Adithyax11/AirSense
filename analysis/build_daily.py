"""Phase 2: hourly measurements + weather -> clean daily table (one row per station-day).

Writes:
  data/daily.csv     the modelling table
  data/coverage.csv  data-quality report per station/parameter
"""
from pathlib import Path

import numpy as np
import pandas as pd
from sqlalchemy import text

from analysis.aqi import aqi_category, pm25_aqi
from ingestion.db import get_engine

OUT = Path(__file__).resolve().parent.parent / "data"
IST = "Asia/Kolkata"

LIMITS = {"pm25": 1000.0, "no2": 500.0}  # above this = sensor error
STUCK_HOURS = 6                          # same value this many hours in a row = stuck
MIN_HOURS = 16                           # need >= 16 valid hours for a daily mean


def read(sql):
    with get_engine().connect() as conn:
        return pd.read_sql(text(sql), conn)


def load_hourly():
    meas = read("select station_id, parameter, ts, value from measurements")
    weather = read(
        "select station_id, ts, temperature_c, humidity_pct, wind_speed_ms, wind_dir_deg, "
        "pressure_hpa, precipitation_mm, boundary_layer_m from weather"
    )
    stations = read("select station_id, name as station from stations")

    for df in (meas, weather):
        df["ts"] = pd.to_datetime(df["ts"], utc=True).dt.tz_convert(IST).dt.floor("h")
        for col in df.columns.difference(["station_id", "parameter", "ts"]):
            df[col] = pd.to_numeric(df[col], errors="coerce")
    return meas, weather, stations


def stuck_mask(s, min_run):
    """True where the same value repeats for >= min_run consecutive hours."""
    new_run = s.ne(s.shift()) | s.isna()
    run_len = s.groupby(new_run.cumsum()).transform("size")
    return (run_len >= min_run) & s.notna()


def clean_hourly(s, parameter):
    neg = s < 0
    cap = s > LIMITS[parameter]
    stuck = stuck_mask(s, STUCK_HOURS) & ~neg & ~cap
    cleaned = s.mask(neg | cap | stuck)
    return cleaned, {"negative": int(neg.sum()), "over_cap": int(cap.sum()), "stuck": int(stuck.sum())}


def daily_from_hourly(s):
    r = s.resample("D")
    d = pd.DataFrame({"mean": r.mean(), "hours": r.count(), "max": r.max()})
    d.loc[d["hours"] < MIN_HOURS, ["mean", "max"]] = np.nan
    today = pd.Timestamp.now(tz=IST).normalize()
    return d[d.index < today]  # drop today: the day isn't finished


def longest_gap(valid):
    run_id = (valid != valid.shift()).cumsum()
    return int((~valid).groupby(run_id).sum().max())


def build_measurement_daily(meas, stations):
    meas = meas[meas["parameter"].isin(LIMITS)]
    names = stations.set_index("station_id")["station"]
    frames = {p: [] for p in LIMITS}
    report = []

    for (sid, param), grp in meas.groupby(["station_id", "parameter"]):
        s = grp.set_index("ts")["value"].sort_index()
        s = s[~s.index.duplicated(keep="last")]
        s = s.reindex(pd.date_range(s.index.min(), s.index.max(), freq="h"))  # gaps -> NaN

        cleaned, removed = clean_hourly(s, param)
        d = daily_from_hourly(cleaned)
        valid = d["mean"].notna()

        report.append({
            "station": names[sid], "parameter": param,
            "first_date": d.index.min().date(), "last_date": d.index.max().date(),
            "days": len(d), "valid_days": int(valid.sum()),
            "pct_valid": round(100 * valid.mean(), 1),
            "longest_gap_days": longest_gap(valid),
            "raw_hours": int(grp["value"].notna().sum()), **removed,
        })

        d = d.rename(columns={"mean": f"{param}_mean", "hours": f"{param}_hours", "max": f"{param}_max"})
        d["station_id"] = sid
        frames[param].append(d.reset_index(names="date"))

    pm = pd.concat(frames["pm25"])
    no2 = pd.concat(frames["no2"]).drop(columns=["no2_max"])
    return pm.merge(no2, on=["station_id", "date"], how="outer"), pd.DataFrame(report)


def build_weather_daily(weather):
    frames = []
    for sid, g in weather.groupby("station_id"):
        g = g.set_index("ts").sort_index()
        r = g.resample("D")
        d = pd.DataFrame({
            "temp_c": r["temperature_c"].mean(),
            "humidity_pct": r["humidity_pct"].mean(),
            "wind_speed_ms": r["wind_speed_ms"].mean(),
            "pressure_hpa": r["pressure_hpa"].mean(),
            "precip_mm": r["precipitation_mm"].sum(min_count=1),
            "blh_mean_m": r["boundary_layer_m"].mean(),
            "blh_max_m": r["boundary_layer_m"].max(),
            "weather_hours": r["temperature_c"].count(),
        })
        rad = np.deg2rad(g["wind_dir_deg"])  # circular mean: average the unit vectors
        d["wind_dir_deg"] = np.rad2deg(np.arctan2(
            np.sin(rad).resample("D").mean(), np.cos(rad).resample("D").mean())) % 360
        d["station_id"] = sid
        frames.append(d.reset_index(names="date"))
    return pd.concat(frames)


def main():
    print(f"Reading from: {get_engine().url.host}")
    meas, weather, stations = load_hourly()
    print(f"Loaded {len(meas):,} measurement rows and {len(weather):,} weather rows")

    meas_daily, report = build_measurement_daily(meas, stations)
    weather_daily = build_weather_daily(weather)

    for df in (meas_daily, weather_daily):
        df["date"] = df["date"].dt.tz_localize(None)  # IST calendar date, no timezone

    daily = (meas_daily.merge(weather_daily, on=["station_id", "date"], how="left")
                       .merge(stations, on="station_id"))
    daily["pm25_aqi"] = pm25_aqi(daily["pm25_mean"])
    daily["aqi_category"] = aqi_category(daily["pm25_aqi"])
    daily = daily.sort_values(["station", "date"])
    daily["date"] = daily["date"].dt.strftime("%Y-%m-%d")

    OUT.mkdir(exist_ok=True)
    daily.to_csv(OUT / "daily.csv", index=False)
    report.to_csv(OUT / "coverage.csv", index=False)

    print(f"\nWrote {len(daily):,} station-days -> data/daily.csv")
    print(f"Date range: {daily['date'].min()} to {daily['date'].max()}")
    print("\nData removed during cleaning (hours):")
    print(report.groupby("parameter")[["raw_hours", "negative", "over_cap", "stuck"]].sum())
    print("\nLowest PM2.5 coverage:")
    print(report[report["parameter"] == "pm25"].sort_values("pct_valid")
          [["station", "first_date", "pct_valid", "longest_gap_days"]].head(6).to_string(index=False))


if __name__ == "__main__":
    main()