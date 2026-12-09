"""CPCB (India) AQI sub-index calculation. Breakpoints are for 24-hour averages, ug/m3."""
import numpy as np
import pandas as pd

# (conc_lo, conc_hi, index_lo, index_hi) per CPCB bracket.
# The last bracket is open-ended in CPCB's table; conc_hi there is only used for the slope.
PM25 = [(0, 30, 0, 50), (31, 60, 51, 100), (61, 90, 101, 200),
        (91, 120, 201, 300), (121, 250, 301, 400), (250, 380, 400, 500)]
NO2 = [(0, 40, 0, 50), (41, 80, 51, 100), (81, 180, 101, 200),
       (181, 280, 201, 300), (281, 400, 301, 400), (400, 480, 400, 500)]

CATEGORIES = ["Good", "Satisfactory", "Moderate", "Poor", "Very Poor", "Severe"]
CATEGORY_BINS = [-0.1, 50, 100, 200, 300, 400, 500]


def _sub_index(conc, brackets):
    c = pd.to_numeric(pd.Series(conc), errors="coerce")
    out = pd.Series(np.nan, index=c.index)
    prev_hi = -np.inf
    for k, (c_lo, c_hi, i_lo, i_hi) in enumerate(brackets):
        in_bracket = c > prev_hi
        if k < len(brackets) - 1:          # last bracket has no upper limit
            in_bracket &= c <= c_hi
        value = (i_hi - i_lo) / (c_hi - c_lo) * (c - c_lo) + i_lo
        out[in_bracket] = value[in_bracket]
        prev_hi = c_hi
    return out.clip(lower=0, upper=500)


def pm25_aqi(conc):
    return _sub_index(conc, PM25)


def no2_aqi(conc):
    return _sub_index(conc, NO2)


def aqi_category(aqi):
    return pd.cut(pd.Series(aqi), bins=CATEGORY_BINS, labels=CATEGORIES)