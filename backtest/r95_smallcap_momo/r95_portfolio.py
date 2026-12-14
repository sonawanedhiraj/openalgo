# ruff: noqa  -- one-off research script, kept as run
"""R95 step 4 - portfolio view of chosen configs: max N new trades per day (earliest entries first), monthly P&L, slippage 0.1/0.2%."""

import sys

import duckdb
import numpy as np
import pandas as pd

P = sys.argv[1] if len(sys.argv) > 1 else "main"
tr = duckdb.sql(f"SELECT * FROM read_parquet('data/trades_{P}.parquet')").df()
ev = duckdb.sql(f"SELECT * FROM read_parquet('data/events_feat_{P}.parquet')").df()
ev["d"] = pd.to_datetime(ev.d)
ev["k"] = np.arange(len(ev))
tr = tr.merge(ev[["k", "d", "symbol", "gap", "r15", "tape15", "croom", "vratio", "cpos"]], on="k")
CFG = {
    "A_vwapdip_3pct_2R": dict(entry="vwapdip", stop="pct3", exit="r2"),
    "B_vwapreclaim_3pct_res": dict(entry="vwapreclaim", stop="pct3", exit="res"),
    "C_vwapdip_3pct_time": dict(entry="vwapdip", stop="pct3", exit="time"),
}
base = (tr.gap >= 0.03) & (tr.tape15 > 0) & (tr.croom >= 0.05)
pd.set_option("display.width", 220)
for name, c in CFG.items():
    t = tr[base & (tr.entry == c["entry"]) & (tr.stop == c["stop"]) & (tr.exit == c["exit"])].copy()
    for cap in (99, 5, 3):
        p = t.sort_values(["d", "ei"]).groupby("d").head(cap)
        p["m"] = p.d.dt.to_period("M")
        mo = p.groupby("m").R.sum() * 10_000
        mo_s20 = p.groupby("m").R_s20.sum() * 10_000
        allm = pd.period_range(p.m.min(), p.m.max(), freq="M")
        mo = mo.reindex(allm, fill_value=0)
        eq = (p.sort_values(["d", "xi"]).R * 10_000).cumsum()
        dd = (eq - eq.cummax()).min()
        print(
            f"{name} cap{cap}/day: n={len(p)} win={(p.R > 0).mean() * 100:.1f}% R={p.R.mean():.3f} t={p.R.mean() / p.R.std() * np.sqrt(len(p)):.2f} "
            f"Rs={p.R.sum() * 10000:,.0f} Rs@0.2%={p.R_s20.sum() * 10000:,.0f} green_m={(mo > 0).mean() * 100:.0f}% maxDD={dd:,.0f} sharpe_m={mo.mean() / mo.std() * np.sqrt(12):.2f}"
        )
        if cap == 3:
            out = pd.DataFrame(
                {
                    "trades": p.groupby("m").size(),
                    "win%": p.groupby("m").R.apply(lambda r: (r > 0).mean() * 100).round(0),
                    "net_Rs": p.groupby("m").R.sum().mul(10_000).round(0),
                    "net_Rs_0.2slip": p.groupby("m").R_s20.sum().mul(10_000).round(0),
                }
            )
            print(out.reindex(allm).fillna(0).to_string())
            print(p.why.value_counts().to_string())
