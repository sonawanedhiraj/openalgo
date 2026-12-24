# ruff: noqa  -- one-off research script, kept as run
import pandas as pd, numpy as np, json

B = "C:/workspace/ai-trade-agent/openalgo/backtest/redbar_fno/"
it = pd.read_csv(B + "sel_trades.csv", chunksize=40000)
s = pd.concat(
    [
        c[(c.setup == "S1a_break_red_k2") & (c.c1_body_pct <= -0.9) & (c.mkt_red_share >= 0.5)]
        for c in it
    ]
)
ix = pd.read_csv(B + "index_daily.csv")
ix = ix[ix.symbol == "NIFTY"].sort_values("d").reset_index(drop=True)
ix["sma"] = ix.close.rolling(20).mean()
ix["dist20"] = (ix.close / ix.sma - 1) * 100
ix["n5"] = ix.close.pct_change(5) * 100
ix["n1"] = ix.close.pct_change() * 100
ix["d50"] = (ix.close / ix.close.rolling(50).mean() - 1) * 100
ix["vol20"] = ix.close.pct_change().rolling(20).std() * 100
p = ix[["dist20", "n5", "n1", "d50", "vol20"]].shift(1)
p["date"] = ix.d
p["ngap"] = (ix.open / ix.close.shift() - 1) * 100
s = s.merge(p, on="date", how="left")
s = s[~((s.dist20 <= -3) | (s.n5 <= -3))]
s["pct"] = s.pts / s.entry * 100
t = pd.to_datetime(s.t_in)
s["mins"] = t.dt.hour * 60 + t.dt.minute - 555
s["risk_pct"] = s.risk / s.entry * 100
s["risk_atr"] = s.risk_pct / s.atr_pct_prev
s["dow"] = t.dt.dayofweek
s["year"] = t.dt.year
s["rel_body"] = s.c1_body_pct - s.mkt_c1_body_med
s["rel_gap"] = s.gap_pct - s.mkt_gap_med
s.to_csv("sig2426.csv", index=False)
d = s[s.year < 2026]
print("disc n", len(d), "days", d.date.nunique(), d.groupby("year").pct.agg(["size", "mean"]))
F = [
    "gap_pct",
    "c1_range_pct",
    "c1_body_pct",
    "c1_close_loc",
    "c1_rvol",
    "atr_pct_prev",
    "c1_range_atr",
    "ret5_prev",
    "turnover_cr_prev20",
    "mkt_red_share",
    "mkt_gap_med",
    "mkt_c1_body_med",
    "dist20",
    "n5",
    "n1",
    "d50",
    "vol20",
    "ngap",
    "mins",
    "risk_pct",
    "risk_atr",
    "dow",
    "rel_body",
    "rel_gap",
    "below_sma20",
    "below_sma50",
]
for f in F:
    x = d[f].astype(float)
    q = x if x.nunique() <= 5 else pd.qcut(x, 5, labels=False, duplicates="drop")
    edges = (
        [] if x.nunique() <= 5 else np.round(x.quantile([0.2, 0.4, 0.6, 0.8]).values, 2).tolist()
    )
    g = d.assign(q=q).groupby(["year", "q"]).pct.mean().unstack().round(3)
    print(f, edges)
    print("  24", g.loc[2024].tolist(), "\n  25", g.loc[2025].tolist())
