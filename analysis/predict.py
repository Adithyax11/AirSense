from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb

from analysis.direct_forecast import HORIZON, LAGS, WX, build_panel

ARTIFACTS = Path(__file__).resolve().parent.parent / "models" / "artifacts"


def forecast(daily):
    """daily has columns day, pm25 for ONE station."""
    df = pd.DataFrame({"date": daily["day"], "station": "s", "pm25_mean": daily["pm25"]})
    for w in WX:
        df[w] = np.nan
    panel = build_panel(df)

    rows = []
    for h in range(1, HORIZON + 1):
        latest = panel[h].tail(1)
        model = xgb.XGBRegressor()
        model.load_model(str(ARTIFACTS / f"forecast_h{h}.json"))
        base = latest["base"].iloc[0]
        change = model.predict(latest[LAGS])[0]
        rows.append({
            "date": latest["target_date"].iloc[0].date(),
            "forecast": float(np.exp(base + change)),
            "persistence": float(np.exp(base)),
        })
    return pd.DataFrame(rows)