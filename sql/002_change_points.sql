CREATE TABLE IF NOT EXISTS change_points (
    method       TEXT NOT NULL,
    date         DATE NOT NULL,
    direction    TEXT NOT NULL,
    before_ugm3  DOUBLE PRECISION,
    after_ugm3   DOUBLE PRECISION,
    change_pct   DOUBLE PRECISION,
    detected_on  DATE,
    PRIMARY KEY (method, date, direction)
);