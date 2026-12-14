# ruff: noqa  -- one-off research script, kept as run
"""R99 check - (1) re-run first-15m movers WITH Kazi's resistance + circuit rules; (2) sanity: raw moves before costs; (3) one trade traced from raw bars."""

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
tr = tr.merge(
    ev[["k", "d", "symbol", "r15o", "gap", "res", "band", "pc", "o15", "h15", "l15", "c15"]], on="k"
)
print(
    "events",
    len(ev),
    "| circuit band known",
    round(ev.band.notna().mean(), 3),
    "| resistance found",
    round(ev.res.notna().mean(), 3),
)
print("band values:", ev.band.value_counts().head(6).to_dict())
tr["rr_res"] = (tr.res - tr.px) / (tr.px - tr.stp)
tr["circ"] = tr.pc * (1 + tr.band)
tr["rr_circ"] = (tr.circ - tr.px) / (tr.px - tr.stp)
k1 = ((tr.rr_res >= 2) | tr.res.isna()) & (tr.rr_circ >= 2) & ((tr.circ > tr.res) | tr.res.isna())
k2 = (tr.rr_res >= 2) & (tr.rr_circ >= 2) & (tr.circ > tr.res)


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
        for nm, m in (("none", None), ("k1_res_or_blue_sky", k1), ("k2_res_required", k2)):
            tt = t if m is None else t[m.loc[t.index]]
            rows.append((thr, en, st, ex, nm) + book(tt))
o = pd.DataFrame(
    rows, columns=["thr", "entry", "stop", "exit", "filt", "days", "trades", "Rs", "Rs20", "t"]
)
o.to_csv("data/r99_kazi_filters.csv", index=False)
print("\n=== all 210 entry/stop/exit combos per threshold, main period 2024-12..2026-12 ===")
print(
    o.groupby(["thr", "filt"])
    .agg(
        cfgs=("Rs", "size"),
        positive=("Rs", lambda x: (x > 0).sum()),
        median_Rs=("Rs", "median"),
        best_Rs=("Rs", "max"),
        median_trades=("trades", "median"),
    )
    .round(0)
    .to_string()
)
print("\n=== top 15 with Kazi filters ===")
print(
    o[o.filt != "none"].sort_values("Rs", ascending=False).head(15).round(2).to_string(index=False)
)
print("\n=== sanity: raw price move per trade, NO costs/slippage (%), r15o>=5% ===")
s = tr[tr.r15o >= 0.05].copy()
s["raw"] = (s.xp / s.px - 1) * 100
s["raw_R"] = (s.xp - s.px) / (s.px - s.stp)
print(
    s.groupby("entry")
    .agg(
        n=("raw", "size"),
        mean_raw_pct=("raw", "mean"),
        win=("raw", lambda x: (x > 0).mean()),
        mean_raw_R=("raw_R", "mean"),
        stop_dist_pct=("px", lambda x: 0),
    )
    .round(3)
    .to_string()
)
print(
    "avg stop distance % by stop:",
    s.assign(sd=(s.px - s.stp) / s.px * 100).groupby("stop").sd.mean().round(2).to_dict(),
)
# trace one trade against raw minute bars
x = s[(s.entry == "orb15") & (s.stop == "low15") & (s.exit == "r2")].sort_values("d").iloc[-3]
m1 = duckdb.sql(
    f"select * from read_parquet('data/m1_maino.parquet') where symbol='{x.symbol}' and ts::DATE='{x.d.date()}' order by ts"
).df()
print(
    f"\n=== trace {x.symbol} {x.d.date()} orb15/low15/r2 ===\n09:15 open {x.o15}  first-15 high {x.h15} low {x.l15}  09:30 close {x.c15} (move {x.r15o * 100:.2f}%)"
)
print(
    "sim: entry minute",
    x.ei,
    "px",
    round(x.px, 2),
    "stop",
    round(x.stp, 2),
    "exit minute",
    x.xi,
    "xp",
    round(x.xp, 2),
    "why",
    x.why,
    "net R",
    round(x.R, 3),
)
m1["i"] = (m1.ts.dt.hour * 60 + m1.ts.dt.minute) - 555
print(
    m1[(m1.i >= x.ei - 1) & (m1.i <= x.ei + 1)][["ts", "open", "high", "low", "close"]].to_string(
        index=False
    )
)
print(
    m1[(m1.i >= x.xi - 1) & (m1.i <= x.xi + 1)][["ts", "open", "high", "low", "close"]].to_string(
        index=False
    )
)
print("R99_DONE")
