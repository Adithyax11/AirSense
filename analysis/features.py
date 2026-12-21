"""Feature table for the driver model: one row per station-day."""
import numpy as np
import pandas as pd

# Main Diwali day. Verify against an official calendar before publishing.
DIWALI = pd.to_datetime(["2018-11-07", "2019-10-27", "2020-11-14", "2021-11-04",
                         "2022-10-24", "2025-10-20", "2026-11-08"])

WEATHER = ["temp_c", "humidity_pct", "wind_speed_ms", "pressure_hpa", "precip_mm",
           "blh_mean_m", "blh_max_m", "wind_dir_sin", "wind_dir_cos"]
CALENDAR = ["month", "day_of_week", "diwali_window", "stubble_season"]
FEATURES = WEATHER + CALENDAR


def add_features(daily):
    df = daily.copy()
    df["date"] = pd.to_datetime(df["date"])

    # wind direction as a point on a circle
    rad = np.deg2rad(df["wind_dir_deg"])
    df["wind_dir_sin"] = np.sin(rad)
    df["wind_dir_cos"] = np.cos(rad)

    # calendar
    df["month"] = df["date"].dt.month
    df["day_of_week"] = df["date"].dt.dayofweek

    # festival: within 3 days either side of Diwali
    dist = pd.concat([(df["date"] - d).dt.days.abs() for d in DIWALI], axis=1).min(axis=1)
    df["diwali_window"] = (dist <= 3).astype(int)

    # stubble-burning season: roughly 15 Oct - 30 Nov
    md = df["date"].dt.month * 100 + df["date"].dt.day
    df["stubble_season"] = ((md >= 1015) & (md <= 1130)).astype(int)

    # target on the log scale
    df["log_pm25"] = np.log(df["pm25_mean"].where(df["pm25_mean"] > 0))
    return df