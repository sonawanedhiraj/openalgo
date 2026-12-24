# ruff: noqa  -- one-off research script, kept as run
from common import *

E = pd.read_csv("../out/r104_all_signals_eval.csv.gz", low_memory=False)
E["date"] = E.date.astype(str)
E["fallback"] = E.fallback.fillna("")
B = pd.read_parquet("../bhav/opt_bhav_2026.parquet")
B["date"] = B.date.dt.strftime("%Y-%m-%d")
B = B[B.contracts > 0]
G = {k: g for k, g in B.groupby(["symbol", "date"])}


def impl(sym, d, px):
    g = G.get((sym, d))
    if g is None:
        return np.nan
    e = g.expiry.min()
    g = g[g.expiry == (sorted(g.expiry.unique())[0])]
    p = g.pivot_table(index="strike", columns="opt", values="close")
    if p.shape[1] < 2:
        return np.nan
    p = p.dropna()
    if p.empty:
        return np.nan
    p["dif"] = (p.CE - p.PE).abs()
    p = p.nsmallest(3, "dif")
    return float((p.index + p.CE - p.PE).median())


U = E[E.fallback.str.contains("f_un|f_bhav")].copy()
U["impl"] = [impl(r.symbol, r.date, r.exit) for r in U.itertuples()]
U["rat"] = U.impl / np.where(U.reason == "time", U.exit, U.entry)
s = U.groupby("symbol").rat.agg(["median", "count"])
print("unadjusted rows", len(U), "skip", U.skip.value_counts(dropna=False).to_dict())
t = U[(U.reason == "time") & U.rat.notna()]
off = t[(t.rat - 1).abs() > 0.015]
print("time-exit rows", len(t), "off >1.5%", len(off))
print(off.sort_values("date")[["date", "symbol", "rat", "skip"]].to_string(max_rows=60))
bad = U[(U.rat - 1).abs() > 0.02]
print("all rows >2% off", len(bad), bad.skip.value_counts().to_dict())
bd = sorted(B.date.unique())
P = B[B.opt == "PE"]
GP = {k: g for k, g in P.groupby(["symbol", "date"])}
n = []
for r in bad.itertuples():
    ch = GP.get((r.symbol, r.date))
    pv = GP.get((r.symbol, bd[bd.index(r.date) - 1]))
    if ch is None or pv is None:
        continue
    x = ch[ch.expiry == pd.Timestamp(r.expiry)]
    if x.empty:
        continue
    ks = np.sort(pv[pv.expiry == pd.Timestamp(r.expiry)].strike.unique())
    if len(ks) == 0:
        continue
    i = int(np.argmin(abs(ks - r.entry * r.rat)))
    K = ks[min(i + 1, len(ks) - 1)]
    q = pv[(pv.expiry == pd.Timestamp(r.expiry)) & (pv.strike == K)]
    n.append((r.date, r.symbol, r.rat, r.K, K, r.oi_lots, q.oi.iloc[0] / x.lot.iloc[0]))
N = pd.DataFrame(n, columns="date symbol rat K_used K_true oi_used oi_true".split())
print("true OI>=500:", (N.oi_true >= 500).sum())
print(N[N.oi_true >= 400].round(2).to_string())
