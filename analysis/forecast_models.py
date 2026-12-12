"""Forecasting models for the backtest.

Every model has the same signature:
    model(history, origin, horizon) -> pd.Series indexed by the forecast dates

`history` is a daily Series (index = date, values = PM2.5, NaN = missing day) that contains
data up to and including `origin`. Nothing after the origin is ever passed in.
"""
import logging
import os

import numpy as np
import pandas as pd

logging.getLogger("cmdstanpy").setLevel(logging.WARNING)
logging.getLogger("prophet").setLevel(logging.WARNING)


def _future_index(origin, horizon):
    return pd.date_range(origin + pd.Timedelta(days=1), periods=horizon, freq="D")


def persistence(history, origin, horizon):
    """Tomorrow = the last known value (ignored if it is more than 3 days old)."""
    valid = history.dropna()
    last = np.nan
    if len(valid) and (origin - valid.index[-1]).days <= 3:
        last = valid.iloc[-1]
    return pd.Series(last, index=_future_index(origin, horizon))


def mean7(history, origin, horizon):
    """Every future day = the average of the last 7 days (needs at least 3 valid days)."""
    recent = history[history.index > origin - pd.Timedelta(days=7)]
    value = recent.mean() if recent.count() >= 3 else np.nan
    return pd.Series(value, index=_future_index(origin, horizon))


def seasonal_naive(history, origin, horizon, lag=365):
    """Each future day = the value on the same date one year earlier."""
    idx = _future_index(origin, horizon)
    return pd.Series([history.get(d - pd.Timedelta(days=lag), np.nan) for d in idx], index=idx)


def _design(dates, k=3, period=365.25):
    """Regression inputs: a constant plus k pairs of yearly sine/cosine waves."""
    t = np.asarray((dates - pd.Timestamp("2025-01-01")).days, dtype=float)
    cols = [np.ones_like(t)]
    for i in range(1, k + 1):
        cols.append(np.sin(2 * np.pi * i * t / period))
        cols.append(np.cos(2 * np.pi * i * t / period))
    return np.column_stack(cols)


def harmonic_ar1(history, origin, horizon, k=3, max_stale=3):
    """Seasonal curve (yearly waves, least squares on log PM2.5) + AR(1) on the leftovers.

    forecast(h) = seasonal(date) + last_residual * phi ** (days since that residual)
    """
    idx = _future_index(origin, horizon)
    nan_result = pd.Series(np.nan, index=idx)

    valid = np.log(history.where(history > 0)).dropna()
    if len(valid) < 200:
        return nan_result

    # 1) seasonal curve
    beta, *_ = np.linalg.lstsq(_design(valid.index, k), valid.values, rcond=None)
    resid = valid - _design(valid.index, k) @ beta

    # 2) day-to-day carry-over of the leftovers, from consecutive valid days only
    daily = resid.reindex(pd.date_range(resid.index.min(), resid.index.max(), freq="D"))
    pairs = pd.concat([daily.shift(1), daily], axis=1).dropna()
    phi = float((pairs.iloc[:, 0] * pairs.iloc[:, 1]).sum() / (pairs.iloc[:, 0] ** 2).sum())
    phi = min(max(phi, 0.0), 0.99)

    # 3) forecast
    seasonal = _design(idx, k) @ beta
    gap = (origin - resid.index[-1]).days            # days since the last valid reading
    if gap > max_stale:
        forecast = seasonal                          # last reading too old: seasonal curve only
    else:
        steps = np.arange(1, horizon + 1) + gap
        forecast = seasonal + resid.iloc[-1] * phi ** steps
    return pd.Series(np.exp(forecast), index=idx)


def prophet_model(history, origin, horizon):
    """Prophet on log(PM2.5): yearly seasonality + trend. Needs Prophet's solver to be allowed."""
    from prophet import Prophet   # imported here so a broken Prophet can't break the other models

    idx = _future_index(origin, horizon)
    train = history.dropna()
    train = train[train > 0]
    if len(train) < 200:
        return pd.Series(np.nan, index=idx)

    df = pd.DataFrame({"ds": train.index, "y": np.log(train.values)})
    m = Prophet(yearly_seasonality=True, weekly_seasonality=False,
                daily_seasonality=False, changepoint_prior_scale=0.05)
    m.fit(df)
    forecast = m.predict(pd.DataFrame({"ds": idx}))
    return pd.Series(np.exp(forecast["yhat"].values), index=idx)


MODELS = {
    "persistence": persistence,
    "mean7": mean7,
    "seasonal_naive": seasonal_naive,
    "harmonic_ar1": harmonic_ar1,
}
if os.getenv("AIRSENSE_PROPHET") == "1":     # only after Smart App Control no longer blocks it
    MODELS["prophet"] = prophet_model