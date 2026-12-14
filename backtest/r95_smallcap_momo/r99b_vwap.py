# ruff: noqa  -- one-off research script, kept as run
"""R99b - add 'price above day average (VWAP) at entry' rule, with and without Kazi resistance/circuit filter. Main 2024-12..2026-12."""

import duckdb
import numpy as np
import pandas as pd

pd.set_option("display.width", 250)
ev = duckdb.sql("select * from read_parquet('data/events_feat_maino.parquet')").df()
ev["k"] = np.arange(len(ev))
ev["d"] = pd.to_datetime(ev.d)
tr = duckdb.sql(
    "select k,entry,stop,exit,why,ei,px,stp,xi,xp,R,R_s20 from read_parquet('data/trades_maino.parquet')"
).df()
tr = tr.merge(ev[["k", "d", "symbol", "r15o", "res", "band", "pc"]], on="k")
# VWAP at entry: from the vwap0.5 stop row of the same event+entry (stop = VWAP_prev * 0.995). No such row => entry price was not above VWAP.
vw = (
    tr[tr.stop == "vwap0.5"]
    .drop_duplicates(["k", "entry"])
    .assign(vwap=lambda x: x.stp / 0.995)[["k", "entry", "vwap"]]
)
tr = tr.merge(vw, on=["k", "entry"], how="left")
tr["above_vwap"] = tr.vwap.notna() & (tr.px > tr.vwap)
tr["rr_res"] = (tr.res - tr.px) / (tr.px - tr.stp)
tr["circ"] = tr.pc * (1 + tr.band)
tr["rr_circ"] = (tr.circ - tr.px) / (tr.px - tr.stp)
kazi = (tr.rr_res >= 2) & (tr.rr_circ >= 2) & (tr.circ > tr.res)


def book(t):
    t = t.sort_values(["d", "ei"]).groupby("d").head(5)
    d = t.groupby("d").agg(R=("R", "sum"), R20=("R_s20", "sum"), n=("R", "size"))
    return (
        len(d),
        int(d.n.sum()),
        d.R.sum() * 1e4,
        d.R20.sum() * 1e4,
        (d.R.mean() / d.R.std() * np.sqrt(len(d)) if len(d) > 2 else np.nan),
    )


rows = []
for thr in (0.03, 0.05, 0.07):
    sub = tr[tr.r15o >= thr]
    for (en, st, ex), t in sub.groupby(["entry", "stop", "exit"]):
        for nm, m in (("vwap_only", t.above_vwap), ("vwap+kazi", t.above_vwap & kazi.loc[t.index])):
            rows.append((thr, en, st, ex, nm) + book(t[m]))
o = pd.DataFrame(
    rows, columns=["thr", "entry", "stop", "exit", "filt", "days", "trades", "Rs", "Rs20", "t"]
)
o.to_csv("data/r99b_vwap.csv", index=False)
print(
    o.groupby(["thr", "filt"])
    .agg(
        cfgs=("Rs", "size"),
        positive=("Rs", lambda x: (x > 0).sum()),
        pos_at_02=("Rs20", lambda x: (x > 0).sum()),
        median_Rs=("Rs", "median"),
        best_Rs=("Rs", "max"),
        median_trades=("trades", "median"),
    )
    .round(0)
    .to_string()
)
print("\n=== VWAP reclaim entry (price dips below average, then crosses back above) ===")
print(
    o[o.entry == "vwapreclaim"]
    .sort_values("Rs", ascending=False)
    .head(10)
    .round(2)
    .to_string(index=False)
)
print("\n=== top 12 overall ===")
print(o.sort_values("Rs", ascending=False).head(12).round(2).to_string(index=False))
s = tr[(tr.r15o >= 0.05) & tr.above_vwap]
s = s.assign(raw=(s.xp / s.px - 1) * 100)
print(
    "\nraw move before costs, above-VWAP entries, 5%+ movers:",
    s.groupby("entry").raw.agg(["mean", "size"]).round(3).to_dict(),
)
print("R99B_DONE")
