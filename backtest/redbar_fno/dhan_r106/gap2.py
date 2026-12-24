# ruff: noqa  -- one-off research script, kept as run
from common import *
from common import _load

for w in (2026, 2425):
    T = load(w) if w == 2425 else _load(w)
    if w == 2425:
        T["pe_bs"], T["px_bs"] = T.pe, T.px
    T = T[T.pe_bs.notna() & T.px_bs.notna()].copy()
    c = lambda a, b: np.array(
        [old_cost(x, y, l, d, 0.01) for x, y, l, d in zip(a, b, T.lot, T.date)]
    )
    bs, mid, re = c(T.pe_bs, T.px_bs), c(T.pe_real, T.px_bs), c(T.pe_real, T.px_real)
    print(
        w,
        len(T),
        "BS",
        bs.sum().round(),
        "entry",
        (mid - bs).sum().round(),
        "exit",
        (re - mid).sum().round(),
        "real",
        re.sum().round(),
    )
    g = re - bs
    print(
        " 10 biggest gaps share",
        np.sort(g)[:10].sum().round(),
        "of",
        g.sum().round(),
        "entry gap % median",
        ((T.pe_real / T.pe_bs - 1) * 100).median().round(2),
        "mean",
        ((T.pe_real / T.pe_bs - 1) * 100).mean().round(2),
        "abs(entry)/risk",
    )
    if w == 2425:
        s = T.spot_in / (T.entry * T.get("f_adj", 1))
        print(
            " fill-minute spot / signal close pct",
            ((s - 1) * 100).describe(percentiles=[0.05, 0.5, 0.95]).round(3).to_dict(),
            "n >1.5% off",
            (abs(s - 1) > 0.015).sum(),
            "gap from these",
            g[(abs(s - 1) > 0.015).values].sum().round(),
        )
        ok = (abs(s - 1) <= 0.015).values
        print(
            " clean rows: n",
            ok.sum(),
            "entry",
            (mid - bs)[ok].sum().round(),
            "exit",
            (re - mid)[ok].sum().round(),
        )
        v = pd.Series(
            [
                ivput(p, x, k, yrs(e, t))
                for p, x, k, e, t in zip(T.pe_real, T.spot_in, T.K, T.expiry, T.in_ts)
            ],
            index=T.index,
        )
        print(
            " median IV: D-1 close",
            T.iv0.median().round(4),
            "real at entry",
            v.median().round(4),
            "D close",
            T.iv1.median().round(4),
            "| real-iv0 pts",
            ((v - T.iv0) * 100).median().round(2),
            "iv1-iv0",
            ((T.iv1 - T.iv0) * 100).median().round(2),
        )
