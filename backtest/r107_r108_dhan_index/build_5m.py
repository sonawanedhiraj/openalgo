# ruff: noqa: B905, C408, E741
"""R101: build NIFTY 50 spot 5-min bars from the Kite 1-min parquets kept by R77
(backtest/noise_boundary_r77/data). Bars are labelled by start time, anchored at 09:15.
Incomplete days (< 70 of 75 bars) are dropped.  python build_5m.py"""

import glob
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
SRC = HERE.parent / "noise_boundary_r77" / "data"
files = sorted(glob.glob(str(SRC / "kite_nifty50_1m_*.parquet"))) + [
    str(SRC / "holdout_nifty50_1m_kite.parquet")
]
m = pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)
m["ts"] = m["ts"].dt.tz_localize(None)
m = m.drop_duplicates("ts").sort_values("ts")
mins = m.ts.dt.hour * 60 + m.ts.dt.minute - (9 * 60 + 15)
m = m[(mins >= 0) & (mins < 375)]
m["date"] = m.ts.dt.normalize() + pd.to_timedelta(
    9 * 60 + 15 + (mins[mins.index.isin(m.index)] // 5) * 5, unit="m"
)
b = (
    m.groupby("date")
    .agg(open=("open", "first"), high=("high", "max"), low=("low", "min"), close=("close", "last"))
    .reset_index()
)
n = b.groupby(b.date.dt.date).date.transform("size")
b = b[n >= 70]
(HERE / "data").mkdir(exist_ok=True)
b.to_csv(HERE / "data" / "nifty_spot_5min.csv", index=False)
print(len(b), "bars,", b.date.dt.date.nunique(), "days,", b.date.min(), "->", b.date.max())
