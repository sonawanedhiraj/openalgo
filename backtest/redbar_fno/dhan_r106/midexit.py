# ruff: noqa  -- one-off research script, kept as run
from common import *
import pickle  # nosec B403 - our own local files

P = pickle.load(open("paths_f.pkl", "rb"))  # nosec B301 - our own local files
for w in (2425, 2026):
    T = load(w)
    o = {k: 0 for k in ("close", "open", "low", "high")}
    n = 0
    g = {}
    for i, r in T.iterrows():
        s = P[(w, i)][1]
        ok = (
            r.reason != "time"
            and not r.fallback
            and pd.notna(r.out_ts)
            and r.out_ts in s.index
            and s.loc[r.out_ts].volume > 0
        )
        n += ok
        for k in o:
            v = net(r.pe_real, s.loc[r.out_ts][k] if ok else r.px_real, r.lot, r.date, 0.01)
            o[k] += v
            if ok:
                g[(r.reason, k)] = g.get((r.reason, k), 0) + v
    print(w, "stop/target/BE exits varied", n, {k: round(v) for k, v in o.items()})
    print("  ", {k: round(v) for k, v in g.items()})
L = pd.read_pickle("live.pkl")
M = {
    "SOLARINDS": (628.5, 590.75),
    "GAIL": (5.04, 4.13),
    "PATANJALI": (20.4, 14.8),
    "MCX": (144.9, 103.8),
    "SWIGGY": (11.1, 14.84),
    "GODREJCP": (22.8, 17.85),
    "UNOMINDA": (40.05, 42.65),
    "INDIGO": (115.95, 73.7),
}  # nosec B301 - our own local files
t = [0, 0, 0]
for r in L.itertuples():
    if r.symbol in M and r.trade_date < "2026-12-18":
        a = [net(*M[r.symbol], r.quantity, r.trade_date, s) for s in (0, 0.01)]
        t = [t[0] + r.net_pnl, t[1] + a[0], t[2] + a[1]]
        print(
            r.trade_date, r.symbol, "live", round(r.net_pnl), "bt0", round(a[0]), "bt1", round(a[1])
        )
print("8 matched net: live", *map(round, t))
