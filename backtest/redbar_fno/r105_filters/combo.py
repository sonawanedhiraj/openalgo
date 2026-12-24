# ruff: noqa  -- one-off research script, kept as run
import pandas as pd, numpy as np, itertools
from datetime import timedelta, date


def lastwd(y, m, w):
    d = date(y + m // 12, m % 12 + 1, 1) - timedelta(1)
    while d.weekday() != w:
        d -= timedelta(1)
    return d


def dte(x):
    x = date.fromisoformat(str(x)[:10])
    y, m = x.year, x.month
    while True:
        e = lastwd(y, m, 3 if (y, m) < (2025, 9) else 1)
        if (e - x).days >= 4:
            return (e - x).days
        y, m = (y, m + 1) if m < 12 else (y + 1, 1)


CONDS = {
    "body<=-1.2": lambda d: d.c1_body_pct <= -1.2,
    "body<=-1.5": lambda d: d.c1_body_pct <= -1.5,
    "body<=-2": lambda d: d.c1_body_pct <= -2,
    "risk>=1.8": lambda d: d.risk_pct >= 1.8,
    "turn>=300": lambda d: d.turnover_cr_prev20 >= 300,
    "turn>=500": lambda d: d.turnover_cr_prev20 >= 500,
    "gap>0.5": lambda d: d.gap_pct > 0.5,
    "gap>1": lambda d: d.gap_pct > 1,
    "relbody<=-1.2": lambda d: d.rel_body <= -1.2,
    "mktbody<=-.35": lambda d: d.mkt_c1_body_med <= -0.35,
    "dte>=10": lambda d: d.dte >= 10,
    "ret5>=0": lambda d: d.ret5_prev >= 0,
    "rvol>=1": lambda d: d.c1_rvol >= 1,
    "atr>=2.7": lambda d: d.atr_pct_prev >= 2.7,
    "mins<=10": lambda d: d.mins <= 10,
}
if __name__ == "__main__":
    s = pd.read_csv("sig2426.csv")
    s = s[s.year < 2026].copy()
    s["dte"] = s.date.map({x: dte(x) for x in s.date.unique()})
    top = s.groupby("date").pct.sum().sort_values().tail(3).index
    s["top"] = s.date.isin(top)
    o = pd.read_csv("opt2425.csv")
    M = {k: f(s).values for k, f in CONDS.items()}
    O = {k: f(o).values for k, f in CONDS.items()}
    R = []
    for n in (1, 2, 3):
        for c in itertools.combinations(CONDS, n):
            m = np.logical_and.reduce([M[k] for k in c])
            om = np.logical_and.reduce([O[k] for k in c])
            r = dict(rule=" & ".join(c), k=n)
            for y in (2024, 2025):
                g = s[m & (s.year == y) & ~s.top]
                r[f"n{y}"] = len(g)
                r[f"m{y}"] = g.pct.mean()
                dm = g.groupby("date").pct.mean()
                r[f"t{y}"] = dm.mean() / dm.std() * len(dm) ** 0.5 if len(dm) > 5 else np.nan
                q = o[om & (o.year == y)]
                r[f"on{y}"] = len(q)
                r[f"ow{y}"] = q.real10.mean()
            R.append(r)
    R = pd.DataFrame(R)
    print("rules scored", len(R))
    R["worst"] = R[["m2024", "m2025"]].min(axis=1)
    R["oworst"] = R[["ow2024", "ow2025"]].min(axis=1)
    R.to_csv("combos.csv", index=False)
    k = R[(R.n2024 >= 150) & (R.n2025 >= 150)]
    pd.set_option("display.width", 250)
    print(len(k))
    print(k.sort_values("worst", ascending=False).head(25).round(2).to_string())
    print(
        "rules with stock mean>=0.51 both years:",
        (k.worst >= 0.51).sum(),
        " option mean>0 both years (on>=25):",
        ((k.oworst > 0) & (k.on2024 >= 25) & (k.on2025 >= 25)).sum(),
    )
    print(
        R[(R.on2024 >= 25) & (R.on2025 >= 25)]
        .sort_values("oworst", ascending=False)
        .head(15)
        .round(2)
        .to_string()
    )
