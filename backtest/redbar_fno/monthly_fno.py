# ruff: noqa  -- one-off research script, kept as run
"""Month-wise P&L of the two working Red Bar variants, per Rs 1 lakh notional per trade, cost shown separately."""

import glob
import os
import sys

import pandas as pd

COST = float(sys.argv[1]) if len(sys.argv) > 1 else 0.05  # round-trip cost, % of underlying
KEEP = ["S1a_break_red_k2", "S2a_break_red_k2"]
t = pd.concat(
    [
        pd.read_csv(f, usecols=["symbol", "setup", "date", "entry", "pts"])
        for f in glob.glob("trades/*.csv")
        if os.path.getsize(f) > 10
    ]
)
t = t[t.setup.isin(KEEP)]
t["gross"] = t.pts / t.entry * 1e5  # Rs on Rs 1 lakh notional
t["cost"] = COST / 100 * 1e5
t["net"] = t.gross - t.cost
t["month"] = t.date.str[:7]
g = t.groupby(["setup", "month"])
m = pd.DataFrame(
    {
        "trades": g.size(),
        "win_pct_gross": g.gross.apply(lambda x: (x > 0).mean() * 100),
        "gross_rs": g.gross.sum(),
        "cost_rs": g.cost.sum(),
        "net_rs": g.net.sum(),
    }
).reset_index()
m["net_per_trade_rs"] = m.net_rs / m.trades
m = m.round(1)
m.to_csv(f"monthly_fno_cost{COST}.csv", index=False)
print(m.to_csv(index=False))
for s, x in m.groupby("setup"):
    print(
        s,
        "months",
        len(x),
        "net+ months",
        (x.net_rs > 0).sum(),
        "gross+ months",
        (x.gross_rs > 0).sum(),
        "tot gross",
        x.gross_rs.sum().round(0),
        "tot cost",
        x.cost_rs.sum().round(0),
        "tot net",
        x.net_rs.sum().round(0),
    )
