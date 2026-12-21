"""Phase 4a: driver model - explains daily PM2.5 from same-day weather + calendar.

This model EXPLAINS, it does not forecast: it sees the weather of the day it predicts.
Target is log(PM2.5), so SHAP values are multiplicative effects (-0.30 ~ 26% lower).

Usage:  python -m analysis.driver_model
Writes: data/shap_values.csv, models/artifacts/driver_model.json
"""
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb

from analysis.features import CALENDAR, FEATURES, WEATHER, add_features

ROOT = Path(__file__).resolve().parent.parent
SPLIT = pd.Timestamp("2026-09-01")       # train: before this date, test: from this date
PARAMS = dict(n_estimators=400, learning_rate=0.03, max_depth=4, subsample=0.8,
              colsample_bytree=0.8, min_child_weight=5, random_state=0)   # not tuned


def metrics(y_log, pred_log):
    y, p = np.exp(y_log), np.exp(pred_log)
    ss_res = ((y_log - pred_log) ** 2).sum()
    ss_tot = ((y_log - y_log.mean()) ** 2).sum()
    return {"MAE": np.mean(np.abs(y - p)), "RMSE": np.sqrt(np.mean((y - p) ** 2)),
            "R2(log)": 1 - ss_res / ss_tot}


def fit(train, cols):
    return xgb.XGBRegressor(**PARAMS).fit(train[cols], train["log_pm25"])


def main():
    daily = pd.read_csv(ROOT / "data" / "daily.csv")
    df = add_features(daily).dropna(subset=["log_pm25"]).reset_index(drop=True)
    train, test = df[df["date"] < SPLIT], df[df["date"] >= SPLIT]
    print(f"train: {len(train):,} station-days up to {train['date'].max().date()}")
    print(f"test:  {len(test):,} station-days from {SPLIT.date()} to {test['date'].max().date()}")

    # 1) baselines and models, scored on the held-out period (ug/m3)
    clim = train.groupby("month")["log_pm25"].mean()      # same-month average from training data
    results = {"climatology (month mean)": metrics(test["log_pm25"], test["month"].map(clim))}
    cal_model = fit(train, CALENDAR)
    results["calendar only"] = metrics(test["log_pm25"], cal_model.predict(test[CALENDAR]))
    model = fit(train, FEATURES)
    results["calendar + weather"] = metrics(test["log_pm25"], model.predict(test[FEATURES]))
    print("\nHeld-out scores (MAE / RMSE in ug/m3, R2 on log scale):")
    print(pd.DataFrame(results).T.round(2).to_string())
        # 1b) anomaly check: does weather explain deviations from the usual level for the month?
    month_mean = train.groupby("month")["log_pm25"].mean()
    tr = train.assign(anom=train["log_pm25"] - train["month"].map(month_mean))
    te = test.assign(anom=test["log_pm25"] - test["month"].map(month_mean))
    anom_model = xgb.XGBRegressor(**PARAMS).fit(tr[WEATHER], tr["anom"])
    pred = anom_model.predict(te[WEATHER])
    skill = 1 - ((te["anom"] - pred) ** 2).sum() / (te["anom"] ** 2).sum()
    corr = np.corrcoef(te["anom"], pred)[0, 1]
    print("\nWeather-only anomaly model, test period:")
    print(f"  mean actual deviation from the training month average = {te['anom'].mean():.2f} (log units)")
    print(f"  skill vs month average = {skill:.3f}  (0 = no better, 1 = perfect)")
    print(f"  correlation of predicted vs actual deviation = {corr:.2f}")
    contrib = anom_model.get_booster().predict(xgb.DMatrix(te[WEATHER]), pred_contribs=True)
    a_imp = pd.Series(np.abs(contrib[:, :-1]).mean(axis=0), index=WEATHER).sort_values(ascending=False)
    print("  weather importance for the deviation (mean |SHAP|, log units):")
    print(a_imp.round(3).to_string())

    # 2) exact TreeSHAP from XGBoost itself; the last column is the base value
    contrib = model.get_booster().predict(xgb.DMatrix(df[FEATURES]), pred_contribs=True)
    shap_df = pd.DataFrame(contrib[:, :-1], columns=[f"shap_{c}" for c in FEATURES])
    base = contrib[:, -1]

    recon = base + shap_df.sum(axis=1).values            # must equal the model's log prediction
    pred_log = model.predict(df[FEATURES])
    print(f"\nSHAP additivity check, max |base + sum(shap) - prediction| = "
          f"{np.abs(recon - pred_log).max():.5f}  (should be ~0)")

    # 3) global importance on the held-out period
    mask = (df["date"] >= SPLIT).values
    imp = shap_df[mask].abs().mean()
    imp.index = [c[5:] for c in imp.index]
    imp = imp.sort_values(ascending=False)
    table = pd.DataFrame({"mean_abs_shap": imp, "typical_swing_pct": (np.exp(imp) - 1) * 100})
    print("\nGlobal importance, test period (log units; swing is approximate):")
    print(table.round(2).to_string())

    # 4) save per-station-day explanations (train rows are in-sample, test rows are held out)
    out = pd.concat([
        df[["station", "date"]].assign(split=np.where(mask, "test", "train"), actual=df["pm25_mean"]),
        pd.DataFrame({"predicted": np.exp(pred_log), "base_value": base}),
        shap_df,
        df[FEATURES].add_prefix("x_"),
    ], axis=1)
    out.to_csv(ROOT / "data" / "shap_values.csv", index=False)
    (ROOT / "models" / "artifacts").mkdir(parents=True, exist_ok=True)
    model.save_model(str(ROOT / "models" / "artifacts" / "driver_model.json"))
    print(f"\nWrote {len(out):,} rows -> data/shap_values.csv and the model -> models/artifacts/")


if __name__ == "__main__":
    main()