# ruff: noqa  -- one-off research script, kept as run
"""Join the two working setups' trades with the stock-day features -> sel_trades.csv (for filter research)."""

import glob
import os

import pandas as pd

KEEP = {"S1a_break_red_k2", "S2a_break_red_k2", "S1a_break_red_k1", "S2a_break_red_k1"}
parts = []
for f in glob.glob("trades_fast/*.csv"):
    if os.path.getsize(f) < 10:
        continue
    t = pd.read_csv(
        f, usecols=["symbol", "setup", "date", "t_in", "entry", "sl", "risk", "pts", "R", "reason"]
    )
    parts.append(t[t.setup.isin(KEEP)])
t = pd.concat(parts, ignore_index=True)
feat = pd.concat([pd.read_csv(f) for f in glob.glob("features/*.csv")], ignore_index=True)
feat["c1_red"] = feat.c1_close < feat.c1_open
breadth = feat.groupby("date").agg(
    mkt_red_share=("c1_red", "mean"),
    mkt_gap_med=("gap_pct", "median"),
    mkt_c1_body_med=("c1_body_pct", "median"),
)
feat = feat.merge(breadth, on="date", how="left")
cols = [
    "symbol",
    "date",
    "gap_pct",
    "c1_range_pct",
    "c1_body_pct",
    "c1_close_loc",
    "c1_rvol",
    "atr_pct_prev",
    "c1_range_atr",
    "below_sma20",
    "below_sma50",
    "ret5_prev",
    "turnover_cr_prev20",
    "mkt_red_share",
    "mkt_gap_med",
    "mkt_c1_body_med",
]
out = t.merge(feat[cols], on=["symbol", "date"], how="left")
out.to_csv("sel_trades.csv", index=False)
feat[["symbol", "date", "c1_red", "gap_pct", "c1_rvol"]].to_csv("feat_min.csv", index=False)
print(len(out), out.isna().mean().round(3).to_dict())
