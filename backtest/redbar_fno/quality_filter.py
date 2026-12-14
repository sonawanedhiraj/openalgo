# ruff: noqa  -- one-off research script, kept as run
"""Quality filter for Red Bar S1/S2 (chosen on 2024-2025, checked on 2026). Run after extract_sel.py.
Rules: first 5-min candle body <= -0.9% (strong red), >= 50% of F&O stocks opened red, max 5 signals/day (earliest first,
ties -> most negative first candle). Prints 2026 month-wise P&L per Rs 1 lakh/trade, cost 0.05% (Rs 50) per trade."""

import pandas as pd

t = pd.read_csv("sel_trades.csv", parse_dates=["t_in"])
t["pct"] = t.pts / t.entry * 100
for s in ["S1a_break_red_k2", "S2a_break_red_k2"]:
    g = t[(t.setup == s) & (t.c1_body_pct <= -0.9) & (t.mkt_red_share >= 0.5)]
    g = g.sort_values(["date", "t_in", "c1_body_pct"]).groupby("date").head(5)
    g = g[g.date.str[:4] == "2026"].assign(gross=lambda x: x.pct * 1000, cost=50.0)
    g["net"] = g.gross - g.cost
    m = g.groupby(g.date.str[:7]).agg(
        trades=("gross", "size"), gross=("gross", "sum"), cost=("cost", "sum"), net=("net", "sum")
    )
    m.loc["Total"] = m.sum()
    print(s)
    print(m.round(0).to_string())
    m.to_csv(f"quality_2026_{s}.csv")
