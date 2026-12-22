# AirSense

PM2.5 forecasting and driver analysis for 20 monitoring stations in Delhi-NCR.

![Dashboard](docs/dashboard.png)

## Architecture

```mermaid
flowchart LR
    A["OpenAQ PM2.5 and NO2"] --> C["Ingestion"]
    B["Open-Meteo weather"] --> C
    C --> D[("PostgreSQL")]
    D --> E["Daily table"]
    E --> F["XGBoost forecast"]
    E --> G["Driver model and SHAP"]
    E --> H["Change-points (PELT, CUSUM)"]
    F --> I["Streamlit dashboard"]
    G --> I
    H --> I
    D --> I
```

A GitHub Actions job loads new data into a hosted Postgres (Neon) every 6 hours.

## Findings
- **Season dominates:** about 33 ug/m3 in Jul-Aug 2025 vs 225 in Nov-Dec 2025.
- **Forecasting is hard to beat:** persistence beat the seasonal and Prophet baselines. XGBoost on recent lags had 2-19% lower MAE than persistence for days 1-7 (28 weekly origins, Jun-Dec 2026). Not significance-tested.
- **Weather:** a city-level model beat the monthly average in 5 of 6 held-out years, but not in 2026. A station-level model did not beat it on Sep-Dec 2026.
- **Change-points:** one autumn upward shift between 2 and 13 October in each of 4 testable years. A fixed-date rule would also catch these.

## Limitations
- Almost no data from late 2022 to early 2025.
- The mix of reporting stations changes over time.
- Change-points are retrospective, and the penalty was chosen after seeing results.
- Weather links are associations, not causes.

## Run the dashboard
Needs Docker, a `.env` (copy `.env.example`), a loaded database and trained artifacts.

```
docker compose up -d --build
```

Open http://localhost:8501.

## Rebuild from scratch
Run `pip install -r requirements.txt`, then:
1. Load data: `ingestion.load_stations`, `load_measurements`, `load_weather`. Older history uses `scripts/backfill_pm25.py` and `backfill_weather.py`.
2. `python -m analysis.build_daily`
3. `python -m analysis.changepoints`, then `python -m scripts.load_change_points`
4. `python -m analysis.city_model`
5. `python -m analysis.train_forecast`