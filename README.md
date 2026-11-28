# AirSense — Pollution Driver Analysis & Forecasting for Delhi-NCR

Forecasts station-level AQI 3–7 days ahead and explains *why* (SHAP),
instead of just reporting today's number.

## Quickstart (dev)
    cp .env.example .env     # fill in OPENAQ_API_KEY and OWM_API_KEY
    make venv && source .venv/bin/activate
    make up                  # starts Postgres
    make check               # verifies DB + API keys

Methodology and findings: to be written in Phase 7.