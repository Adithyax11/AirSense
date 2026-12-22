"""Phase 5: change-point detection on the city-wide daily PM2.5 series.

Two methods:
  PELT (ruptures)  shifts in the mean level of log PM2.5 (regime changes, including seasonal ones)
  CUSUM            departures from the usual SEASONAL pattern (what PELT's seasonal splits cannot show)
Usage:  python -m analysis.changepoints
Writes: data/city_daily.csv, data/change_points.csv
"""
from pathlib import Path

import numpy as np
import pandas as pd
import ruptures as rpt

ROOT = Path(__file__).resolve().parent.parent
MIN_STATIONS = 5       # was 8; older years have only ~14 stations
MAX_GAP = 10           # was 5
MIN_SEGMENT = 60       # was 90      # drop segments shorter than this (days)
MIN_SIZE = 7           # PELT: shortest allowed regime (days)
SWEEP_C = [2, 4, 8, 16, 32, 64]    # PELT penalty multipliers to compare
SWEEP_H = [4, 6, 8, 10]            # CUSUM thresholds to compare
CHOSEN_C = 32                       # placeholders until we have seen the sweep
CHOSEN_H = 8
CUSUM_K = 0.5
AUTUMN = ("10-01", "11-10")        # window where the post-monsoon / stubble-season rise is expected


def city_series():
    """Mean of log PM2.5 across stations, per day, keeping days with >= MIN_STATIONS stations."""
    df = pd.read_csv(ROOT / "data" / "daily.csv", parse_dates=["date"])
    df["log_pm25"] = np.log(df["pm25_mean"].where(df["pm25_mean"] > 0))
    g = df.dropna(subset=["log_pm25"]).groupby("date")["log_pm25"].agg(["mean", "count"])
    g = g[g["count"] >= MIN_STATIONS]
    return g["mean"], g["count"]


def segments(city):
    """Contiguous pieces of the series: short gaps interpolated, long gaps split."""
    full = city.reindex(pd.date_range(city.index.min(), city.index.max(), freq="D"))
    missing = full.isna()
    run_len = missing.groupby((missing != missing.shift()).cumsum()).transform("size")
    brk = missing & (run_len > MAX_GAP)
    seg_id = (brk & ~brk.shift(fill_value=False)).cumsum()      # increments at the start of each long gap
    out = []
    for _, s in full[~brk].groupby(seg_id[~brk]):
        s = s.interpolate(limit_area="inside")
        if len(s) >= MIN_SEGMENT:
            out.append(s)
    return out


def noise_sigma(segs):
    """Robust estimate of day-to-day noise from first differences."""
    d = np.concatenate([np.diff(s.values) for s in segs])
    return np.median(np.abs(d)) / 0.6745 / np.sqrt(2)


def pelt_change_points(segs, mult, sigma, n_total):
    pen = mult * sigma ** 2 * np.log(n_total)
    rows = []
    for k, s in enumerate(segs):
        bounds = [0] + rpt.Pelt(model="l2", min_size=MIN_SIZE, jump=1).fit(
            s.values.reshape(-1, 1)).predict(pen=pen)           # predict() ends with len(s)
        for a, b, c in zip(bounds[:-2], bounds[1:-1], bounds[2:]):
            before, after = s.iloc[a:b].mean(), s.iloc[b:c].mean()
            rows.append({"segment": k, "date": s.index[b],
                         "before_ugm3": np.exp(before), "after_ugm3": np.exp(after),
                         "direction": "up" if after > before else "down",
                         "change_pct": 100 * (np.exp(after - before) - 1)})
    return pd.DataFrame(rows, columns=["segment", "date", "before_ugm3", "after_ugm3", "direction", "change_pct"])


def seasonal_profile(city):
    """Typical log PM2.5 for each day of the year (average over years, 31-day smoothing)."""
    prof = city.groupby(city.index.dayofyear).mean().reindex(range(1, 367)).interpolate(limit_direction="both")
    ext = pd.concat([prof.iloc[-15:], prof, prof.iloc[:15]])     # wrap around the year end
    smooth = ext.rolling(31, center=True).mean().iloc[15:-15]
    smooth.index = prof.index
    return smooth


def cusum_alarms(segs, profile, h, k=CUSUM_K):
    """Two-sided CUSUM on standardised deviations from the seasonal profile."""
    anoms = [s - profile.reindex(s.index.dayofyear).values for s in segs]
    allv = pd.concat(anoms)
    mu, sd = allv.mean(), allv.std()
    rows = []
    for si, a in enumerate(anoms):
        z = ((a - mu) / sd).values
        pos = neg = 0.0
        p0 = n0 = 0
        for i, v in enumerate(z):
            pos = max(0.0, pos + v - k)
            neg = max(0.0, neg - v - k)
            if pos == 0.0:
                p0 = i + 1
            if neg == 0.0:
                n0 = i + 1
            if pos > h or neg > h:
                up = pos > h
                start = min(p0 if up else n0, len(a) - 1)
                rows.append({"segment": si, "date": a.index[start], "detected_on": a.index[i],
                             "direction": "up" if up else "down"})
                pos = neg = 0.0
                p0 = n0 = i + 1
    return pd.DataFrame(rows, columns=["segment", "date", "detected_on", "direction"])


def eligible_autumns(city):
    return [y for y in sorted(set(city.index.year))
            if len(city[(city.index >= f"{y}-09-20") & (city.index <= f"{y}-11-20")]) >= 45]


def autumn_hits(cp, years):
    """{year: [dates of UP change-points inside the autumn window]}"""
    return {y: list(cp[(cp["direction"] == "up") & (cp["date"] >= f"{y}-{AUTUMN[0]}")
                       & (cp["date"] <= f"{y}-{AUTUMN[1]}")]["date"].dt.strftime("%m-%d"))
            for y in years}


def main():
    city, counts = city_series()
    pd.DataFrame({"pm25": np.exp(city), "n_stations": counts}).to_csv(ROOT / "data" / "city_daily.csv")

    segs = segments(city)
    n_total = sum(len(s) for s in segs)
    sigma = noise_sigma(segs)
    years = eligible_autumns(pd.concat(segs))
    print(f"{len(city):,} city-days -> {len(segs)} segments, {n_total:,} days used")
    for s in segs:
        print(f"  segment {s.index[0].date()} to {s.index[-1].date()} ({len(s)} days)")
    print(f"noise sigma (log units) = {sigma:.3f}; eligible autumns: {years}")

    print("\nPELT penalty sweep (penalty = mult * sigma^2 * ln(n)):")
    rows = []
    for mult in SWEEP_C:
        cp = pelt_change_points(segs, mult, sigma, n_total)
        hits = autumn_hits(cp, years)
        rows.append({"mult": mult, "change_points": len(cp),
                     "per_year": round(len(cp) / (n_total / 365), 1),
                     "autumn_hit": f"{sum(bool(v) for v in hits.values())}/{len(years)}"})
    print(pd.DataFrame(rows).to_string(index=False))
    for mult in (16, 32):
        cp = pelt_change_points(segs, mult, sigma, n_total)
        print(f"PELT at mult={mult}: " + ", ".join(
            f"{d:%Y-%m-%d}{'+' if x == 'up' else '-'}" for d, x in zip(cp['date'], cp['direction'])))

    pelt = pelt_change_points(segs, CHOSEN_C, sigma, n_total)
    print(f"\nPELT at mult={CHOSEN_C}: up-shifts inside {AUTUMN[0]}..{AUTUMN[1]} (month-day) per autumn:")
    for y, d in autumn_hits(pelt, years).items():
        print(f"  {y}: {d if d else 'none'}")
    print("\nAll PELT change-points at the chosen setting:")
    print(pelt.assign(date=pelt["date"].dt.date).round(1).to_string(index=False))

    profile = seasonal_profile(city)
    print("\nCUSUM threshold sweep (alarms on deviations from the seasonal profile):")
    sweep = []
    for h in SWEEP_H:
        cu = cusum_alarms(segs, profile, h)
        sweep.append({"h": h, "alarms": len(cu), "per_year": round(len(cu) / (n_total / 365), 1)})
    print(pd.DataFrame(sweep).to_string(index=False))
    cusum = cusum_alarms(segs, profile, CHOSEN_H)
    print(f"\nCUSUM alarms at h={CHOSEN_H} (date = estimated start, detected_on = alarm day):")
    print(cusum.assign(date=cusum["date"].dt.date, detected_on=cusum["detected_on"].dt.date)
          .drop(columns="segment").to_string(index=False))

    out = pd.concat([
        pelt.assign(method="pelt", detected_on=pd.NaT),
        cusum.assign(method="cusum", before_ugm3=np.nan, after_ugm3=np.nan, change_pct=np.nan),
    ], ignore_index=True)[["method", "date", "direction", "before_ugm3", "after_ugm3", "change_pct", "detected_on"]]
    out.sort_values("date").to_csv(ROOT / "data" / "change_points.csv", index=False)
    print("\nWrote data/city_daily.csv and data/change_points.csv")


if __name__ == "__main__":
    main()