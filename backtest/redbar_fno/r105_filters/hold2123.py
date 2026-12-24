# ruff: noqa  -- one-off research script, kept as run
import pandas as pd, numpy as np
from combo import dte

P = "C:/workspace/ai-trade-agent/openalgo/backtest/redbar_fno/"


def prep(sel, ixf):
    s = pd.concat(
        [
            c[(c.setup == "S1a_break_red_k2") & (c.c1_body_pct <= -0.9) & (c.mkt_red_share >= 0.5)]
            for c in pd.read_csv(sel, chunksize=40000)
        ]
    )
    ix = pd.read_csv(ixf)
    ix = ix[ix.symbol == "NIFTY"].sort_values("d").reset_index(drop=True)
    p = pd.DataFrame(
        {
            "date": ix.d,
            "dist20": ((ix.close / ix.close.rolling(20).mean() - 1) * 100).shift(1),
            "n5": (ix.close.pct_change(5) * 100).shift(1),
        }
    )
    s = s.merge(p, on="date", how="left")
    s = s[~((s.dist20 <= -3) | (s.n5 <= -3))].copy()
    s["pct"] = s.pts / s.entry * 100
    s["year"] = s.date.str[:4].astype(int)
    s["dte"] = s.date.map({x: dte(x) for x in s.date.unique()})
    a = s.turnover_cr_prev20 >= 500
    s["ALL"] = True
    s["A"] = a
    s["B"] = a & (s.c1_body_pct <= -1.5)
    s["C"] = a & (s.ret5_prev >= 0)
    s["D"] = (s.turnover_cr_prev20 >= 300) & (s.gap_pct > 0.5)
    s["E"] = a & (s.c1_body_pct <= -1.2) & (s.dte >= 10)
    return s.sort_values(["t_in", "symbol"])


def line(g, lab):
    if len(g) < 5:
        print(lab, "n", len(g))
        return
    d = g.groupby("date").pct.mean()
    w = g.pct.sort_values()
    tot = g.groupby("date").pct.sum().sort_values()
    ex = g[~g.date.isin(tot.tail(3).index)]
    print(
        f"{lab:14s} n{len(g):5d} days{len(d):4d} mean{g.pct.mean():7.3f}% exTop3days{ex.pct.mean():7.3f}% win{(g.pct > 0).mean() * 100:5.1f}% dayT{d.mean() / d.std() * len(d) ** 0.5:5.2f}"
    )


if __name__ == "__main__":
    h = prep("sel_trades.csv", "index_daily.csv")
    h = h[h.date >= "2021-01-01"]
    print("HOLDOUT 2: 2021-23 stock move per trade, short side, gross")
    print(
        h.groupby("year").size().to_dict(),
        "symbols",
        h.symbol.nunique(),
        "dates",
        h.date.min(),
        h.date.max(),
    )
    o = prep(P + "sel_trades.csv", P + "index_daily.csv")
    for nm, x in (
        ("2021-23", h),
        ("2024", o[o.year == 2024]),
        ("2025", o[o.year == 2025]),
        ("2026", o[o.year == 2026]),
    ):
        print("--", nm)
        for r in ["ALL", *"ABCDE"]:
            line(x[x[r]], r)
        if nm == "2021-23":
            for y in (2021, 2022, 2023):
                for r in ["ALL", *"ABCDE"]:
                    line(x[x[r] & (x.year == y)], f"  {y} {r}")
    print("VEHICLE V: first 5 signals a day, short the stock, net % per trade")
    allx = pd.concat([h, o])
    for r in ["ALL", *"ABCDE"]:
        f = allx[allx[r]].groupby("date").head(5)
        for c in (0.06, 0.10, 0.15):
            print(
                r,
                c,
                {y: (len(g), round(g.pct.mean() - c, 3)) for y, g in f.groupby("year")},
                "dayT %.2f"
                % (
                    (lambda d: (d.mean() - c) / d.std() * len(d) ** 0.5)(
                        f.groupby("date").pct.mean()
                    )
                ),
            )
