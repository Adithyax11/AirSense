"""Phase 4a v2: city-level driver model, one row per DAY, heavily regularised.

Station-level rows repeat each day's weather ~20 times, which lets trees memorise days.
Usage: python -m analysis.city_model
"""
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb

from analysis.driver_model import metrics
from analysis.features import CALENDAR, FEATURES, WEATHER, add_features

ROOT = Path(__file__).resolve().parent.parent
SPLIT = pd.Timestamp("2026-09-01")
MIN_STATIONS = 8
PARAMS = dict(n_estimators=200, learning_rate=0.05, max_depth=2, subsample=0.8,
              colsample_bytree=0.8, min_child_weight=15, reg_lambda=5.0, random_state=0)


def city_frame(daily):
    df = add_features(daily).dropna(subset=["log_pm25"])
    g = df.groupby("date")
    city = pd.concat([g[WEATHER].mean(), g[CALENDAR].first(),
                      g["log_pm25"].mean().rename("log_pm25"),
                      g.size().rename("n_stations")], axis=1)
    city = city[city["n_stations"] >= MIN_STATIONS].reset_index()
    city["year"] = city["date"].dt.year
    return city


def anomaly_fit_score(train, test):
    """Weather-only model of the deviation from each month's usual level."""
    month_mean = train.groupby("month")["log_pm25"].mean()
    tr = train["log_pm25"] - train["month"].map(month_mean)
    te = test["log_pm25"] - test["month"].map(month_mean)
    ok = te.notna()
    model = xgb.XGBRegressor(**PARAMS).fit(train[WEATHER], tr)
    pred = model.predict(test.loc[ok, WEATHER])
    skill = 1 - ((te[ok] - pred) ** 2).sum() / (te[ok] ** 2).sum()
    return model, skill, np.corrcoef(te[ok], pred)[0, 1], int(ok.sum())


def main():
    city = city_frame(pd.read_csv(ROOT / "data" / "daily.csv"))
    print(f"{len(city):,} city-days, {city['date'].min().date()} to {city['date'].max().date()}")

    # 1) the single split, same dates as before
    train, test = city[city["date"] < SPLIT], city[city["date"] >= SPLIT]
    clim = train.groupby("month")["log_pm25"].mean()
    res = {"climatology (month mean)": metrics(test["log_pm25"], test["month"].map(clim))}
    for name, cols in (("calendar only", CALENDAR), ("calendar + weather", FEATURES)):
        m = xgb.XGBRegressor(**PARAMS).fit(train[cols], train["log_pm25"])
        res[name] = metrics(test["log_pm25"], m.predict(test[cols]))
    print(f"\nSingle split: train {len(train)} days, test {len(test)} days (MAE/RMSE in ug/m3)")
    print(pd.DataFrame(res).T.round(2).to_string())

    # 2) leave-one-year-out: does weather explain deviations from the monthly norm?
    print("\nLeave-one-year-out, weather-only anomaly model (skill > 0 beats the month average):")
    rows = []
    for year, g in city.groupby("year"):
        if len(g) < 60:
            continue
        _, skill, corr, n = anomaly_fit_score(city[city["year"] != year], g)
        rows.append({"year": year, "days": n, "skill": skill, "corr": corr})
    table = pd.DataFrame(rows)
    print(table.round(3).to_string(index=False))
    print(f"\nyears with skill > 0: {(table['skill'] > 0).sum()} of {len(table)}")

    # 3) which weather variables the model leans on (fit on all days, so in-sample)
    model, *_ = anomaly_fit_score(city, city)
    contrib = model.get_booster().predict(xgb.DMatrix(city[WEATHER]), pred_contribs=True)
    imp = pd.Series(np.abs(contrib[:, :-1]).mean(axis=0), index=WEATHER).sort_values(ascending=False)
    print("\nWeather importance for deviations (mean |SHAP|, log units, in-sample):")
    print(imp.round(3).to_string())
    shap_vals = pd.DataFrame(contrib[:, :-1], columns=WEATHER)
    direction = {c: city[c].corr(shap_vals[c], method="spearman") for c in WEATHER}
    print("\nDirection (Spearman of value vs its SHAP; + = higher value -> higher PM2.5):")
    print(pd.Series(direction).round(2).sort_values().to_string())

    month_mean = city.groupby("month")["log_pm25"].transform("mean")
    out = city[["date", "year", "month"]].copy()
    out["actual_dev"] = city["log_pm25"] - month_mean          # actual deviation from the month's norm (log)
    out["base"] = contrib[:, -1]                               # model's baseline deviation
    out = pd.concat([out, shap_vals.add_prefix("shap_"), city[WEATHER].add_prefix("x_")], axis=1)
    out.to_csv(ROOT / "data" / "city_shap.csv", index=False)
    table.to_csv(ROOT / "data" / "loyo_skill.csv", index=False)
    print("\nWrote data/city_shap.csv and data/loyo_skill.csv")


if __name__ == "__main__":
    main()