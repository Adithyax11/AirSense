from pathlib import Path

import pandas as pd
import xgboost as xgb

from analysis.direct_forecast import HORIZON, LAGS, PARAMS, build_panel

ROOT = Path(__file__).resolve().parent.parent
ARTIFACTS = ROOT / "models" / "artifacts"

ARTIFACTS.mkdir(parents=True, exist_ok=True)
panel = build_panel(pd.read_csv(ROOT / "data" / "daily.csv"))

for h in range(1, HORIZON + 1):
    train = panel[h][panel[h]["target"].notna()]
    model = xgb.XGBRegressor(**PARAMS).fit(train[LAGS], train["target"])
    model.save_model(str(ARTIFACTS / f"forecast_h{h}.json"))
    print(f"day {h}: {len(train):,} rows")