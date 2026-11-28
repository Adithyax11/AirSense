-- AirSense schema (Phase 1)

CREATE TABLE IF NOT EXISTS stations (
    station_id        SERIAL PRIMARY KEY,
    source            TEXT NOT NULL,              -- 'openaq', 'waqi', ...
    source_station_id TEXT NOT NULL,              -- id in the source system
    name              TEXT NOT NULL,
    city              TEXT,
    latitude          DOUBLE PRECISION NOT NULL,
    longitude         DOUBLE PRECISION NOT NULL,
    is_active         BOOLEAN NOT NULL DEFAULT TRUE,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (source, source_station_id)
);

CREATE TABLE IF NOT EXISTS measurements (
    station_id  INTEGER NOT NULL REFERENCES stations(station_id),
    parameter   TEXT NOT NULL,                    -- 'pm25', 'no2', 'pm10', ...
    ts          TIMESTAMPTZ NOT NULL,             -- UTC, hourly
    value       DOUBLE PRECISION,                 -- NULL allowed (sensor reported nothing)
    unit        TEXT,
    ingested_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (station_id, parameter, ts)
);

CREATE INDEX IF NOT EXISTS idx_measurements_ts ON measurements (ts);

CREATE TABLE IF NOT EXISTS weather (
    station_id            INTEGER NOT NULL REFERENCES stations(station_id),
    ts                    TIMESTAMPTZ NOT NULL,   -- UTC, hourly
    temperature_c         DOUBLE PRECISION,
    humidity_pct          DOUBLE PRECISION,
    wind_speed_ms         DOUBLE PRECISION,
    wind_dir_deg          DOUBLE PRECISION,
    pressure_hpa          DOUBLE PRECISION,
    precipitation_mm      DOUBLE PRECISION,
    boundary_layer_m      DOUBLE PRECISION,
    source                TEXT NOT NULL,          -- 'open-meteo', 'owm'
    ingested_at           TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (station_id, ts)
);

CREATE INDEX IF NOT EXISTS idx_weather_ts ON weather (ts);

CREATE TABLE IF NOT EXISTS ingestion_log (
    run_id         SERIAL PRIMARY KEY,
    job            TEXT NOT NULL,                 -- 'backfill_measurements', 'weather', ...
    started_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at    TIMESTAMPTZ,
    rows_upserted  INTEGER,
    status         TEXT NOT NULL DEFAULT 'running',  -- running | ok | failed
    notes          TEXT
);