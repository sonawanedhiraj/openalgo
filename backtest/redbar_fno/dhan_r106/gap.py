# ruff: noqa  -- one-off research script, kept as run
from common import *
import pickle  # nosec B403 - our own local files

P = pickle.load(open("paths_f.pkl", "rb"))  # nosec B301 - our own local files
for w in (2026, 2425):
    T = load(w)
    if w == 2425:
        T["pe_bs"], T["px_bs"] = T.pe, T.px
    T = T[T.pe_bs.notna() & T.px_bs.notna()].copy()
    rows = []
    curve = []
    for i, r in T.iterrows():
        sp, s = P[(w, i)]
        c = lambda a, b: old_cost(a, b, r.lot, r.date, 0.01)
        bs = c(r.pe_bs, r.px_bs)
        real = c(r.pe_real, r.px_real)
        si = sp.get(r.in_ts, np.nan)
        si = r.spot_in if np.isnan(si) else si
        # back out the BS iv used at entry, then move spot+time to the real fill minute
        v = ivput(
            r.pe_bs, r.entry * r.f_adj if w == 2425 else r.spot_in, r.K, yrs(r.expiry, r.bar_end)
        )
        pe_t = bsput(si, r.K, yrs(r.expiry, r.in_ts), v) if v == v else r.pe_bs
        a1 = c(pe_t, r.px_bs) - bs
        a2 = c(r.pe_real, r.px_bs) - c(pe_t, r.px_bs)
        b = real - c(r.pe_real, r.px_bs)
        rows.append(
            (
                bs,
                real,
                a1,
                a2,
                b,
                v,
                ivput(r.pe_real, si, r.K, yrs(r.expiry, r.in_ts)),
                r.reason,
                bool(r.fallback),
                r.in_ts.strftime("%H:%M"),
            )
        )
        if abs(si / r.spot_in - 1) < 0.02:
            for h in (
                "09:25",
                "09:30",
                "09:45",
                "10:00",
                "11:00",
                "12:00",
                "13:00",
                "14:00",
                "15:00",
                "15:14",
            ):
                t = pd.Timestamp(r.date + " " + h)
                q = s[(s.index >= t) & (s.index < t + pd.Timedelta("5min")) & (s.volume > 0)]
                if len(q) and t >= r.bar_end and q.index[0] in sp.index:
                    u = q.index[0]
                    z = ivput(q.close.iloc[0], sp[u], r.K, yrs(r.expiry, u))
                    iv0 = r.iv0 if w == 2425 else np.nan
                    curve.append(
                        (h, i, z, bsput(sp[u], r.K, yrs(r.expiry, u), z) if z == z else np.nan)
                    )
    D = pd.DataFrame(rows, columns="bs real timing iv_entry exit v_bs v_real reason fb tin".split())
    print("\n==", w, "n", len(D), "BS", round(D.bs.sum()), "REAL", round(D.real.sum()))
    print(
        "gap parts (sum, per trade)",
        {k: (round(D[k].sum()), round(D[k].mean())) for k in ("timing", "iv_entry", "exit")},
        "check",
        round(D.bs.sum() + D[["timing", "iv_entry", "exit"]].sum().sum() - D.real.sum()),
    )
    print(
        "entry IV bs/real median",
        D.v_bs.median().round(3),
        D.v_real.median().round(3),
        "real higher in",
        ((D.v_real > D.v_bs).mean() * 100).round(),
        "%",
    )
    print(
        D.groupby("reason")[["bs", "real", "timing", "iv_entry", "exit"]]
        .agg("sum")
        .round()
        .assign(n=D.groupby("reason").size())
        .to_string()
    )
    print(
        D.groupby(D.tin <= "09:30")[["timing", "iv_entry", "exit"]]
        .mean()
        .round()
        .assign(n=D.groupby(D.tin <= "09:30").size())
        .to_string()
    )
    C = pd.DataFrame(curve, columns="h i iv p".split()).pivot_table(
        index="i", columns="h", values="iv"
    )
    C = C[C["09:25"].notna() & C["15:14"].notna()]
    print("real IV by time, trades entered 09:25 with both ends, n", len(C))
    print((C.median() * 100).round(1).to_dict())
    print("IV change 09:25->15:14 pts: median", ((C["15:14"] - C["09:25"]) * 100).median().round(2))
