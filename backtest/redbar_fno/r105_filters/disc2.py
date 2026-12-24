# ruff: noqa  -- one-off research script, kept as run
import pandas as pd, numpy as np

s = pd.read_csv("sig2426.csv")
d = s[s.year < 2026].copy()
day = d.groupby("date").pct.agg(["size", "mean", "sum"]).sort_values("sum")
print(day.tail(6))
print(day.head(4))
top = day.tail(3).index
dx = d[~d.date.isin(top)]
print("ex top3 days", dx.groupby("year").pct.agg(["size", "mean"]))


def st(m, x=d):
    r = []
    for y in (2024, 2025):
        g = x[m.reindex(x.index) & (x.year == y)]
        gd = g.groupby("date").pct.mean()
        gx = g[~g.date.isin(top)]
        r.append(
            f"{y}: n{len(g)} days{len(gd)} mean{g.pct.mean():.2f} exTop{gx.pct.mean():.2f} dayT{gd.mean() / gd.std() * len(gd) ** 0.5:.1f}"
        )
    return " | ".join(r)


C = {
    "all": d.pct.notna(),
    "body<=-1.2": d.c1_body_pct <= -1.2,
    "body<=-1.5": d.c1_body_pct <= -1.5,
    "body<=-2": d.c1_body_pct <= -2,
    "body<=-2.5": d.c1_body_pct <= -2.5,
    "risk>=1.8": d.risk_pct >= 1.8,
    "risk>=2.4": d.risk_pct >= 2.4,
    "turn>=300": d.turnover_cr_prev20 >= 300,
    "turn>=500": d.turnover_cr_prev20 >= 500,
    "mktbody<=-.35": d.mkt_c1_body_med <= -0.35,
    "mktbody<=-.5": d.mkt_c1_body_med <= -0.5,
    "red>=.7": d.mkt_red_share >= 0.7,
    "red>=.8": d.mkt_red_share >= 0.8,
    "relbody<=-1.5": d.rel_body <= -1.5,
    "range_atr>=.75": d.c1_range_atr >= 0.75,
    "rvol>=2": d.c1_rvol >= 2,
    "ret5>=5": d.ret5_prev >= 5,
    "ret5<=-3": d.ret5_prev <= -3,
    "mins<=10": d.mins <= 10,
    "mins>10": d.mins > 10,
    "gap<0": d.gap_pct < 0,
    "gap>1": d.gap_pct > 1,
    "d50<0": d.d50 < 0,
    "vol20>=.8": d.vol20 >= 0.8,
    "dow mon": d.dow == 0,
    "dow thu/fri": d.dow >= 3,
}
for k, m in C.items():
    print(f"{k:15s}", st(m))
# real-priced option trades, 2024-25
t = pd.read_csv(
    "C:/workspace/ai-trade-agent/wt-802/backtest/redbar_fno/dhan_r103/r103_trades.csv.gz"
)
t = t[(t.variant == "book_strike") & (t.year < 2026)].copy()
t["stk"] = (t.entry - t.exit) / t.entry * 100
f = s.drop(
    columns=[
        "entry",
        "risk",
        "pts",
        "reason",
        "setup",
        "year",
        "c1_body_pct",
        "mkt_red_share",
        "dist20",
        "t_in",
        "sl",
        "R",
    ]
)
t = t.merge(f, on=["symbol", "date"], how="left")
t["risk_pct"] = t.risk / t.entry * 100
t["dte"] = (pd.to_datetime(t.expiry) - pd.to_datetime(t.date)).dt.days
t["prem_pct"] = t.pe_real / t.strike * 100
t["otm"] = (t.spot_in.fillna(t.entry) / t.strike - 1) * 100
u = t[t.real10.notna()].copy()
u["ret"] = u.real10 / (u.pe_real * u.lot) * 100
print(
    "opt n",
    len(u),
    "mean",
    u.real10.mean(),
    "all-unpriced",
    len(t) - len(u),
    "stk mean priced/unpriced",
    u.stk.mean(),
    t[t.real10.isna()].stk.mean(),
)
b = np.polyfit(u.stk, u.ret, 1)
print("prem% ret = a*stk+b", b, "breakeven stock move %", -b[1] / b[0])
for c in [
    "dte",
    "iv0",
    "prem_pct",
    "contracts_prev",
    "turnover_prev_lakh",
    "c1_body_pct",
    "risk_pct",
    "turnover_cr_prev20",
    "mkt_red_share",
    "mkt_c1_body_med",
    "rel_body",
    "atr_pct_prev",
    "vol20",
    "mins",
    "c1_range_atr",
]:
    q = pd.qcut(u[c], 4, duplicates="drop")
    g = (
        u.groupby([q, "year"], observed=True)
        .agg(n=("real10", "size"), net=("real10", "mean"), ret=("ret", "mean"), stk=("stk", "mean"))
        .round(2)
        .unstack()
    )
    print(c)
    print(g.to_string())
u.to_csv("opt2425.csv", index=False)
