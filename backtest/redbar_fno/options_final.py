# ruff: noqa  -- one-off research script, kept as run
"""Final S1 options book (chosen on 2024-2025): ITM1 put (one strike above ATM), nearest expiry >= D+4 days,
quality filters + max 5/day (from options_tune.py), and a monthly stop: no new trades for the rest of the month once
that month's net P&L reaches -Rs 50,000. Prints 2026 month-wise per 1 lot/trade. Run after options_tune.py."""

import pandas as pd

O = pd.read_csv("opt_tune_trades.csv", parse_dates=["t_in"])
O = O[O.date <= "2026-11-13"]  # option bhavcopy ends 13 Nov 2026
g = O[
    (O.setup == "S1a_break_red_k2") & (O.expiry_kind == "near") & (O.strike_kind == "ITM1")
].sort_values("t_in")
keep = []
for m, x in g.groupby(g.date.str[:7]):
    cum = 0.0
    for r in x.itertuples():
        keep.append(r.Index)
        cum += r.net10
        if cum <= -50000:
            break
g = g.loc[keep]
g = g[g.year == 2026]
mo = g.groupby(g.date.str[:7]).agg(
    trades=("net10", "size"),
    gross=("gross", "sum"),
    cost=("cost10", "sum"),
    net=("net10", "sum"),
    net_2pct_slip=("net20", "sum"),
    premium_avg=("premium", "mean"),
)
mo.loc["Total"] = mo.sum()
mo.loc["Total", "premium_avg"] = g.premium.mean()
print(mo.round(0).astype(int).to_string())
mo.to_csv("options_final_2026_S1.csv")
