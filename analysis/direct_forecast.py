"""Phase 4b: direct multi-horizon forecast of PM2.5, scored against persistence.

For each forecast origin t0 and horizon h (1-7), an XGBoost model predicts the CHANGE in log PM2.5
from the last known value (persistence) to day t0+h. Variants:
  xgb_lags       recent PM2.5 dynamics + time of year (no weather)
  xgb_wx_origin  + weather anomalies observed on the origin day (usable in a real forecast)
  xgb_wx_oracle  + the weather that ACTUALLY happened on the target day (upper bound, not deployable)
Training only uses rows whose target date is <= t0, so nothing from the future leaks in.

Usage:  python -m analysis.direct_forecast
Writes: data/direct_forecast_predictions.csv
"""
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb

ROOT = Path(__file__).resolve().parent.parent
HORIZON = 7
FIRST_ORIGIN = pd.Timestamp("2026-06-01")
STEP_DAYS = 7
WINTER_FROM = pd.Timestamp("2026-10-26")

WX = ["temp_c", "humidity_pct", "wind_speed_ms", "pressure_hpa", "precip_mm", "blh_mean_m"]
LAGS = ["level", "d1", "m7", "m30", "doy_sin", "doy_cos"]
VARIANTS = {
    "xgb_lags": LAGS,
    "xgb_wx_origin": LAGS + [f"wx_{w}" for w in WX],
    "xgb_wx_oracle": LAGS + [f"or_{w}" for w in WX],
}
MODELS = ["persistence"] + list(VARIANTS)
PARAMS = dict(n_estimators=150, learning_rate=0.05, max_depth=3, min_child_weight=30,
              subsample=0.8, colsample_bytree=0.8, reg_lambda=5.0, random_state=0)   # not tuned


def build_panel(daily):
    """{h: DataFrame} with one row per station-day: features at that day + the target at day+h."""
    daily = daily.copy()
    daily["date"] = pd.to_datetime(daily["date"])
    per_station = []
    for station, g in daily.groupby("station"):
        g = g.set_index("date").sort_index()
        g = g.reindex(pd.date_range(g.index.min(), g.index.max(), freq="D"))   # gaps become NaN rows
        ly = np.log(g["pm25_mean"].where(g["pm25_mean"] > 0))
        base = ly.ffill(limit=3)                         # last known value, same rule as persistence
        doy = 2 * np.pi * g.index.dayofyear / 365.25

        feats = pd.DataFrame({
            "station": station, "origin": g.index, "base": base, "level": base,
            "d1": base - base.shift(1),
            "m7": base - ly.rolling(7, min_periods=3).mean(),
            "m30": base - ly.rolling(30, min_periods=10).mean(),
            "doy_sin": np.sin(doy), "doy_cos": np.cos(doy),
        }, index=g.index)
        norm = {w: g[w].rolling(30, min_periods=10).mean() for w in WX}   # window ends at the origin day
        for w in WX:
            feats[f"wx_{w}"] = g[w] - norm[w]

        by_h = {}
        for h in range(1, HORIZON + 1):
            f = feats.copy()
            f["horizon"] = h
            f["target_date"] = g.index + pd.Timedelta(days=h)
            f["actual_log"] = ly.shift(-h)
            f["target"] = f["actual_log"] - base
            for w in WX:
                f[f"or_{w}"] = g[w].shift(-h) - norm[w]      # weather on the target day (oracle)
            by_h[h] = f
        per_station.append(by_h)
    return {h: pd.concat([s[h] for s in per_station], ignore_index=True) for h in range(1, HORIZON + 1)}


def run(panel, origins):
    rows = []
    for i, t0 in enumerate(origins, 1):
        for h in range(1, HORIZON + 1):
            p = panel[h]
            train = p[(p["target_date"] <= t0) & p["target"].notna()]   # targets already observed at t0
            test = p[(p["origin"] == t0) & p["base"].notna()]
            if test.empty:
                continue
            out = test[["station", "origin", "horizon", "target_date"]].copy()
            out["actual"] = np.exp(test["actual_log"])           # NaN where the actual is missing
            out["persistence"] = np.exp(test["base"])
            for name, cols in VARIANTS.items():
                model = xgb.XGBRegressor(**PARAMS).fit(train[cols], train["target"])
                out[name] = np.exp(test["base"] + model.predict(test[cols]))
            rows.append(out)
        print(f"  origin {i}/{len(origins)} ({t0.date()})", flush=True)
    return pd.concat(rows, ignore_index=True)


def show(title, df):
    print(f"\n=== {title}: {len(df):,} rows, {df['origin'].nunique()} origins, {df['station'].nunique()} stations")
    mae, rmse, win = {}, {}, {}
    for h, g in df.groupby("horizon"):
        err = {m: (g[m] - g["actual"]).abs() for m in MODELS}
        mae[h] = {m: err[m].mean() for m in MODELS}
        rmse[h] = {m: np.sqrt(((g[m] - g["actual"]) ** 2).mean()) for m in MODELS}
        win[h] = {m: (err[m] < err["persistence"]).mean() for m in MODELS if m != "persistence"}
    mae, rmse, win = pd.DataFrame(mae).T, pd.DataFrame(rmse).T, pd.DataFrame(win).T
    print("\nMAE (ug/m3) by forecast day:\n" + mae.round(1).to_string())
    print("\nRMSE (ug/m3) by forecast day:\n" + rmse.round(1).to_string())
    print("\nMAE skill vs persistence (+ = better, 0 = tie):")
    print((1 - mae.drop(columns="persistence").div(mae["persistence"], axis=0)).round(3).to_string())
    print("\nShare of rows where the model's error is smaller than persistence's:")
    print(win.round(2).to_string())


def main():
    daily = pd.read_csv(ROOT / "data" / "daily.csv")
    last_day = pd.to_datetime(daily["date"]).max()
    origins = pd.date_range(FIRST_ORIGIN, last_day - pd.Timedelta(days=HORIZON), freq=f"{STEP_DAYS}D")
    print(f"{len(origins)} origins from {origins[0].date()} to {origins[-1].date()}")

    res = run(build_panel(daily), origins)
    res = res.dropna()                                   # need an actual and a forecast from every model
    res.to_csv(ROOT / "data" / "direct_forecast_predictions.csv", index=False)

    show("All origins", res)
    winter = res[res["origin"] >= WINTER_FROM]
    if len(winter):
        show("Winter origins (from 26 Oct 2026)", winter)


if __name__ == "__main__":
    main()