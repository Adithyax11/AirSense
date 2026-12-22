import numpy as np
import pandas as pd

daily = pd.read_csv("data/daily.csv", parse_dates=["date"]).dropna(subset=["pm25_mean"])
daily["log_pm"] = np.log(daily["pm25_mean"].clip(lower=1))
wide = daily.pivot(index="date", columns="station_id", values="log_pm")

cps = pd.read_csv("data/change_points.csv", parse_dates=["date"])
day = pd.Timedelta(days=1)

for cp in cps.itertuples():
    before = wide.loc[cp.date - 14 * day : cp.date - day]
    after = wide.loc[cp.date : cp.date + 13 * day]
    common = (before.count() >= 7) & (after.count() >= 7)
    diff = (after.loc[:, common].mean() - before.loc[:, common].mean()).mean()
    print(
        f"{cp.date.date()}  stations {before.count(axis=1).mean():4.1f} -> "
        f"{after.count(axis=1).mean():4.1f}  common {common.sum():2d}  "
        f"same-station change {(np.exp(diff) - 1) * 100:+.0f}%"
    )