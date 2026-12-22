import pandas as pd
import plotly.express as px
import streamlit as st
import numpy as np
from sqlalchemy import text
from analysis.predict import forecast

from ingestion.db import get_engine


@st.cache_data(ttl=3600)
def query(sql, **params):
    with get_engine().connect() as conn:
        return pd.read_sql(text(sql), conn, params=params)


st.set_page_config(page_title="AirSense", layout="wide")
st.title("AirSense: Delhi-NCR PM2.5")

stations = query("SELECT station_id, name FROM stations ORDER BY name")
names = dict(zip(stations["station_id"].tolist(), stations["name"]))
station_id = st.selectbox("Station", list(names), format_func=names.get)

daily = query(
    """
    SELECT date(ts AT TIME ZONE 'Asia/Kolkata') AS day, AVG(value) AS pm25
    FROM measurements
    WHERE station_id = :sid AND parameter = 'pm25' AND value BETWEEN 0 AND 1000
    GROUP BY 1
    HAVING COUNT(*) >= 16
    ORDER BY 1
    """,
    sid=station_id,
)

if daily.empty:
    st.warning("No data for this station.")
    st.stop()

# asfreq adds the missing days as blanks, so gaps show as gaps
series = daily.set_index(pd.to_datetime(daily["day"]))["pm25"].asfreq("D")

fig = px.line(x=series.index, y=series, labels={"x": "Date", "y": "PM2.5 (ug/m3)"})

changes = query("SELECT date, direction FROM change_points WHERE method = 'pelt'")
for cp in changes.itertuples():
    color = "red" if cp.direction == "up" else "green"
    fig.add_vline(x=pd.Timestamp(cp.date), line_dash="dash", line_color=color)

st.plotly_chart(fig)
st.caption("Dashed lines: city-wide level shifts (red up, green down).")
st.subheader("7-day forecast")
st.write(f"Based on data up to {daily['day'].iloc[-1]}")
st.dataframe(forecast(daily).round(0), hide_index=True)
st.caption(
    "In backtests (Jun-Dec 2026) the model's average error was 2-19% lower than "
    "persistence. A modest edge, not yet significance-tested."
)
st.subheader("Weather conditions, city-wide")

city = pd.read_csv("data/city_shap.csv", parse_dates=["date"])
day = city.sort_values("date").iloc[-1]
gap = (np.exp(day["actual_dev"]) - 1) * 100
side = "above" if gap > 0 else "below"
st.write(f"On {day['date'].date()}, PM2.5 was {abs(gap):.0f}% {side} the usual level for that month.")

labels = {
    "blh_mean_m": "Mixing layer height (m)",
    "pressure_hpa": "Pressure (hPa)",
    "precip_mm": "Rain (mm)",
    "wind_speed_ms": "Wind speed (m/s)",
    "temp_c": "Temperature (C)",
    "humidity_pct": "Humidity (%)",
}
rows = [
    {
        "condition": label,
        "value": round(day[f"x_{name}"], 1),
        "linked effect %": round((np.exp(day[f"shap_{name}"]) - 1) * 100),
    }
    for name, label in labels.items()
]
table = pd.DataFrame(rows).sort_values("linked effect %", key=abs, ascending=False)
st.dataframe(table, hide_index=True)
st.caption(
    "Associations from a weather-only model, not causes, and they won't add up to the figure above. "
    "This model did no better than the monthly average on held-out 2026 data, so read it with caution."
)