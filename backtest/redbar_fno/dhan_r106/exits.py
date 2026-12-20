# ruff: noqa  -- one-off research script, kept as run
from common import *
import pickle, sys  # nosec B403 - our own local files

P = pickle.load(open("paths_f.pkl", "rb"))  # nosec B301 - our own local files
RES = []
per = {}
hm = lambda d, t: pd.Timestamp(f"{d} {t}")
for w in (2425, 2026):
    T = load(w)
    N = {}
    hold = {}
    for i, r in T.iterrows():
        sp, s = P[(w, i)]
        end = r.out_ts if pd.notna(r.out_ts) else hm(r.date, "15:14")
        w1 = s[(s.index > r.in_ts) & (s.index < end) & (s.volume > 0)]
        px = r.px_real
        # deep-ITM minutes where the strike left ATM+-3: intrinsic on real spot
        ab = sp[(sp.index > r.in_ts) & (sp.index < end) & ~sp.index.isin(s.index)]
        ab = ab[abs(ab / r.spot_in - 1) < 0.2]
        sy = pd.DataFrame({"close": np.maximum(r.K - ab, 0.05), "high": 0.0})
        A = pd.concat([w1[["close", "high"]], sy[sy.close > r.pe_real]]).sort_index()
        C, H, ts = A.close.values, A.high.values, A.index
        n = lambda q, so=0.01: net(r.pe_real, q, r.lot, r.date, 0.01, so)

        def first(m, alt=None):
            j = np.flatnonzero(m)
            return n(C[j[0]]) if len(j) else n(px)

        f = r.f_adj
        S = sp.reindex(ts).values if len(ts) else np.array([])
        ent, risk = r.entry * f, r.risk * f
        if w == 2425:
            ent = r.spot_in
            risk = r.risk * r.spot_in / r.entry
        o = {"base (live rules)": n(px)}
        for k in (10, 15, 20, 30, 50, 75, 100):
            o[f"TP +{k}%"] = first(C >= r.pe_real * (1 + k / 100))
            j = np.flatnonzero(H >= r.pe_real * (1 + k / 100))
            o[f"~TP +{k}% limit-touch"] = n(r.pe_real * (1 + k / 100), 0) if len(j) else n(px)
        for k in (0.5, 1, 1.5):
            o[f"stock {k}R"] = first(S <= ent - k * risk)
        for k in (0.5, 1, 1.5):
            o[f"stock move {k}%"] = first(S <= ent * (1 - k / 100))
        for a in (10, 20, 30):
            for g in (1 / 3, 0.5):
                pk = np.maximum.accumulate(np.maximum(C, r.pe_real)) if len(C) else C
                o[f"trail arm {a}% give {g:.2f}"] = first(
                    (pk >= r.pe_real * (1 + a / 100)) & (C <= pk - g * (pk - r.pe_real))
                )
        for t in ("10:00", "10:30", "11:30", "12:30", "14:00"):
            o["time " + t] = first(ts >= hm(r.date, t))
        for k, v in o.items():
            N.setdefault(k, []).append(v)
    X = pd.DataFrame(N)
    X["date"] = T.date.values
    per[w] = X
    for k in N:
        v = X[k]
        d = v.groupby(X.date).sum()
        e = d.cumsum()
        RES.append(
            (
                w,
                k,
                len(v),
                (v > 0).mean() * 100,
                v.sum(),
                v.mean(),
                v.sum() - v.nlargest(3).sum(),
                (e - e.cummax()).min(),
                v.mean() / v.std() * len(v) ** 0.5,
                (v - X["base (live rules)"]).mean()
                / max((v - X["base (live rules)"]).std(), 1e-9)
                * len(v) ** 0.5,
            )
        )
D = pd.DataFrame(RES, columns="per rule n win net avg ex3 maxdd t t_vs_base".split())
D.to_csv("exits_fixed.csv", index=False)
pickle.dump(per, open("per_f.pkl", "wb"))
Z = D.pivot(index="rule", columns="per", values=["win", "net", "avg", "ex3", "maxdd", "t_vs_base"])
print(Z.loc[list(N)].round(1).to_string())
