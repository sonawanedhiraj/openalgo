# ruff: noqa  -- one-off research script, kept as run
from common import *
import pickle  # nosec B403 - our own local files

P = pickle.load(open("paths_f.pkl", "rb"))  # nosec B301 - our own local files
for w in (2425, 2026):
    T = load(w)
    for s in (0, 0.005, 0.01):
        o = {}
        for k in (None, 10, 15, 20, 30, 50):
            v = []
            for i, r in T.iterrows():
                q = r.px_real
                if k:
                    x = P[(w, i)][1]
                    x = x[
                        (x.index > r.in_ts)
                        & (
                            x.index
                            < (r.out_ts if pd.notna(r.out_ts) else pd.Timestamp(r.date + " 15:14"))
                        )
                        & (x.volume > 0)
                    ]
                    h = x[x.close >= r.pe_real * (1 + k / 100)]
                    if len(h):
                        q = h.close.iloc[0]
                v.append(net(r.pe_real, q, r.lot, r.date, s))
            o[k or "base"] = round(sum(v))
        print(w, "slip", s, o)
    ret = T.px_real / T.pe_real - 1
    print(
        w,
        "base winners avg prem move",
        ret[ret > 0].mean().round(3),
        "losers",
        ret[ret <= 0].mean().round(3),
        "share of gross win from trades > +50%",
        ((T.px_real - T.pe_real) * T.lot)[ret > 0.5].sum().round(),
        "n",
        (ret > 0.5).sum(),
    )
    cost = (0.02 * (T.pe_real + T.px_real) / 2 * T.lot).sum()
    print(
        "slippage cost @1%/leg",
        round(cost),
        "charges",
        round(
            sum(
                (r.px_real - r.pe_real) * r.lot - net(r.pe_real, r.px_real, r.lot, r.date, 0)
                for r in T.itertuples()
            )
        ),
    )
    if w == 2026:
        z = T[T.fallback.str.contains("beyond") & (T.reason == "time")]
        intr = (z.K - z.spot_out).clip(lower=0)
        print("max() bias: trades", len(z), "Rs", round(((z.px_real - intr) * z.lot).sum()))
        print(
            "cost model effect",
            round(
                sum(
                    net(r.pe_real, r.px_real, r.lot, r.date, 0.01)
                    - old_cost(r.pe_real, r.px_real, r.lot, r.date, 0.01)
                    for r in T.itertuples()
                )
            ),
        )
        late = T[(T.in_wait > 2)]
        print("entry wait>2min", len(late), "real10", round(late.real10.sum()))
