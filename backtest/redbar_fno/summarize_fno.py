# ruff: noqa  -- one-off research script, kept as run
"""Pool the per-symbol trade files and score every setup variant. Returns are % of the stock price.
Costs are round-trip, in % of the underlying (stock-option spread + charges, delta-adjusted)."""

import glob
import os
import sys

import numpy as np
import pandas as pd

OUT = sys.argv[1]
COSTS = [0.0, 0.05, 0.10]
parts = []
for f in glob.glob(os.path.join(OUT, "trades", "*.csv")):
    if os.path.getsize(f) > 10:
        parts.append(
            pd.read_csv(f, usecols=["symbol", "setup", "date", "entry", "pts", "R", "risk"])
        )
t = pd.concat(parts, ignore_index=True)
t["pct"] = t.pts / t.entry * 100
t["risk_pct"] = t.risk / t.entry * 100
t["year"] = t.date.str[:4]
alldays = pd.Index(sorted(t.date.unique()))
rows = []
for s, g in t.groupby("setup"):
    for c in COSTS:
        p = g.pct - c
        daily = (
            p.groupby(g.date).mean().reindex(alldays, fill_value=0.0)
        )  # capital split across that day's trades
        gw, gl = p[p > 0].sum(), -p[p < 0].sum()
        sym = p.groupby(g.symbol).mean()
        yr = p.groupby(g.year).mean()
        rows.append(
            dict(
                setup=s,
                cost=c,
                n=len(g),
                syms=g.symbol.nunique(),
                win=(p > 0).mean(),
                avgR=g.R.mean(),
                risk_pct=g.risk_pct.median(),
                avg_pct=p.mean(),
                PF=gw / gl if gl else np.nan,
                sharpe=daily.mean() / daily.std() * np.sqrt(250),
                syms_pos=(sym > 0).mean(),
                worst_yr=yr.min(),
                **{f"y{k}": v for k, v in yr.items()},
            )
        )
r = pd.DataFrame(rows)
r.to_csv(os.path.join(OUT, "summary_fno.csv"), index=False)
pd.set_option("display.width", 260, "display.max_rows", 500, "display.max_columns", 30)
print(f"{t.symbol.nunique()} symbols, {len(t)} trades, {t.date.min()}..{t.date.max()}")
for c in COSTS:
    print(f"\n=== cost {c}% ===")
    print(
        r[r.cost == c]
        .drop(columns="cost")
        .sort_values("avg_pct", ascending=False)
        .round(3)
        .to_string(index=False)
    )
