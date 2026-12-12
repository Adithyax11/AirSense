"""Phase 3: rolling-origin backtest of baselines vs Prophet.

Usage:
    python -m analysis.backtest                  # all stations in STATIONS
    python -m analysis.backtest "Anand Vihar"    # quick smoke test on one station
Writes data/backtest_predictions.csv and prints MAE / RMSE per forecast day.
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from analysis.forecast_models import MODELS

DATA = Path(__file__).resolve().parent.parent / "data"

STATIONS = ["Anand Vihar", "R K Puram", "Rohini", "Okhla Phase-2", "Indirapuram", "Sector 11"]
HORIZON = 7
FIRST_ORIGIN = pd.Timestamp("2026-06-01")
STEP_DAYS = 7
WINTER_FROM = pd.Timestamp("2026-10-26")   # origins from here on = the current winter


def load_series(daily, name):
    s = (daily[daily["short"] == name].set_index("date")["pm25_mean"].sort_index())
    return s.reindex(pd.date_range(s.index.min(), s.index.max(), freq="D"))  # missing days = NaN


def run_backtest(daily, stations):
    last_day = daily["date"].max()
    origins = pd.date_range(FIRST_ORIGIN, last_day - pd.Timedelta(days=HORIZON), freq=f"{STEP_DAYS}D")
    print(f"{len(origins)} origins from {origins[0].date()} to {origins[-1].date()}")

    rows = []
    for name in stations:
        s = load_series(daily, name)
        for i, origin in enumerate(origins, 1):
            history = s[s.index <= origin]           # <- nothing after the origin is visible
            actual = s.reindex(pd.date_range(origin + pd.Timedelta(days=1), periods=HORIZON, freq="D"))
            for model_name, model in MODELS.items():
                fc = model(history, origin, HORIZON)
                for h, (date, value) in enumerate(fc.items(), 1):
                    rows.append({"station": name, "origin": origin, "horizon": h, "date": date,
                                 "actual": actual.loc[date], "model": model_name, "forecast": value})
            if i % 9 == 0:
                print(f"  {name}: {i}/{len(origins)} origins done")
        print(f"[{name}] done")
    return pd.DataFrame(rows)


def to_wide(res):
    """One row per (station, origin, horizon) with a column per model; keep rows every model has."""
    res = res.dropna(subset=["actual"])
    wide = res.pivot(index=["station", "origin", "horizon", "date", "actual"],
                     columns="model", values="forecast").reset_index()
    before = len(wide)
    wide = wide.dropna(subset=list(MODELS))
    print(f"\nScored rows: {len(wide):,} (dropped {before - len(wide):,} where a model had no forecast)")
    return wide


def score(wide):
    out = []
    for h, g in wide.groupby("horizon"):
        for m in MODELS:
            err = g[m] - g["actual"]
            out.append({"horizon": h, "model": m,
                        "MAE": err.abs().mean(), "RMSE": np.sqrt((err ** 2).mean())})
    return pd.DataFrame(out)


def show(title, wide):
    s = score(wide)
    print(f"\n=== {title} ({len(wide):,} rows)")
    for metric in ("MAE", "RMSE"):
        print(f"\n{metric} (ug/m3) by forecast day:")
        print(s.pivot(index="horizon", columns="model", values=metric)[list(MODELS)].round(1).to_string())


def main():
    stations = sys.argv[1:] or STATIONS
    daily = pd.read_csv(DATA / "daily.csv", parse_dates=["date"])
    daily["short"] = daily["station"].str.split(",").str[0]

    unknown = set(stations) - set(daily["short"])
    if unknown:
        raise SystemExit(f"Unknown stations: {unknown}\nAvailable: {sorted(daily['short'].unique())}")

    res = run_backtest(daily, stations)
    wide = to_wide(res)
    wide.to_csv(DATA / "backtest_predictions.csv", index=False)

    show("All origins (Jun-Dec 2026)", wide)
    winter = wide[wide["origin"] >= WINTER_FROM]
    if len(winter):
        show("Winter origins only (from 26 Oct 2026)", winter)


if __name__ == "__main__":
    main()