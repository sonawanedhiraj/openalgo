# ruff: noqa  -- one-off research script, kept as run
import pandas as pd, numpy as np, duckdb

E = pd.read_csv("../out/r104_all_signals_eval.csv.gz", low_memory=False)
E["fallback"] = E.fallback.fillna("")
try:
    duckdb.connect("C:/workspace/ai-trade-agent/openalgo/db/historify.duckdb", read_only=True)
    print("historify readable")
except Exception as x:
    print("historify locked:", str(x)[:120])
B = pd.read_parquet("../bhav/opt_bhav_2026.parquet")
print(B.columns.tolist(), B.opt.unique())
B = B[B.opt == "PE"]
B["date"] = B.date.dt.strftime("%Y-%m-%d")
G = {k: g for k, g in B.groupby(["symbol", "date"])}
bd = sorted(B.date.unique())
ev = E[E.f_adj.notna()]
print(
    "evaluated",
    len(ev),
    "f fallback rows",
    ev.fallback.str.contains("f_bhav").sum(),
    "unadj",
    ev.fallback.str.contains("f_un").sum(),
)
good = ev[~ev.fallback.str.contains("f_")]
print(
    "good f: share ==1 within 0.1%",
    ((good.f_adj - 1).abs() < 0.001).mean(),
    good[(good.f_adj - 1).abs() > 0.001][["date", "symbol", "f_adj"]].to_string(max_rows=40),
)
bad = ev[ev.fallback.str.contains("f_bhav")].copy()
print((100 * (bad.f_adj - 1)).describe().round(2).to_dict())
print(
    bad.groupby(bad.date.str[:7])
    .f_adj.agg(lambda s: (abs(s - 1) > 0.002).mean())
    .round(2)
    .to_dict()
)


def strike(r, f):
    ch = G.get((r.symbol, r.date))
    if ch is None:
        return None
    c = ch[ch.expiry == pd.Timestamp(r.expiry)]
    if c.empty:
        return None
    ks = np.sort(c.strike.unique())
    i = int(np.argmin(abs(ks - r.entry * f)))
    k = ks[min(i + 1, len(ks) - 1)]
    i = bd.index(r.date)
    p = G.get((r.symbol, bd[i - 1])) if i else None
    oi = np.nan
    if p is not None:
        q = p[(p.expiry == pd.Timestamp(r.expiry)) & (p.strike == k)]
        if len(q):
            oi = q.oi.iloc[0] / c.lot.iloc[0]
    return k, oi


def fs(r):
    g = good[good.symbol == r.symbol]
    if g.empty:
        return 1.0
    # nearest later day first: back-adjustment factor only shrinks to 1 going forward
    j = (pd.to_datetime(g.date) - pd.Timestamp(r.date)).abs().values.argmin()
    f = g.f_adj.iloc[j]
    return (
        f
        if abs(f - r.f_adj) < 0.02 and abs(f - 1) > 0.001
        else (r.f_adj if abs(r.f_adj - 1) > 0.03 else 1.0)
    )


out = []
for r in bad.itertuples():
    f = fs(r)
    x = strike(r, f)
    if x:
        out.append((r.date, r.symbol, r.skip, r.K, x[0], r.oi_lots, x[1], r.f_adj, f))
o = pd.DataFrame(out, columns="date symbol skip K K2 oi oi2 f f2".split())
ch = o[o.K != o.K2]
print("fallback rows", len(o), "strike changes", len(ch))
print(ch.skip.value_counts().to_dict())
print("now >=300 lots D-1:", (ch.oi2 >= 300).sum(), ">=500", (ch.oi2 >= 500).sum())
print(ch[ch.oi2 >= 300].to_string())
