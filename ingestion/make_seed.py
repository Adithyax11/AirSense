"""Build stations_seed.csv from stations_candidates.csv using a chosen ID list."""
from pathlib import Path

import pandas as pd

HERE = Path(__file__).parent

CHOSEN_IDS = [
    # Delhi
    235, 6938, 6960, 17, 8239, 6931, 50, 10486, 5404, 5613, 6358, 8235, 10831, 8472,
    # NCR
    301, 6980, 6924, 7005, 10908, 6972,
]

COLS = ["source", "source_station_id", "name", "city", "latitude", "longitude"]


def main():
    df = pd.read_csv(HERE / "stations_candidates.csv")
    seed = df[df["source_station_id"].isin(CHOSEN_IDS)][COLS]

    missing = set(CHOSEN_IDS) - set(seed["source_station_id"])
    if missing:
        raise SystemExit(f"IDs not found in candidates: {missing}")

    seed.to_csv(HERE / "stations_seed.csv", index=False)
    print(f"Wrote {len(seed)} stations")
    print(seed[["source_station_id", "name", "city"]].to_string(index=False))


if __name__ == "__main__":
    main()