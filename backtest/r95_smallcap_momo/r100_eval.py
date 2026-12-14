# ruff: noqa  -- one-off research script, kept as run
"""R100 eval - every Kazi rule always ON (price>=100, ADV20>=1L, wick, resistance above, reward to resistance >= 2R, circuit >= resistance).
Varied (all reported): move anchor {prev close 7-10%, prev close >=7%, prev close >=5%, 09:15 open >=7%, open >=5%} x trend {hourly EMA200, 200 DMA, none}
x entry {brk, ema, gap} x volume {any, first-15m volume >= 2x its 20-day avg}. Book: max 5/day. Main 2024-12..2026-12 and holdout 2022-03..2024-10."""

import itertools

import duckdb
import numpy as np
import pandas as pd

pd.set_option("display.width", 260)


def ld(P, A):
    t = duckdb.sql(f"SELECT * FROM read_parquet('data/r100_trades_{P}_{A}.parquet')").df()
    t["d"] = pd.to_datetime(t.d)
    return t


T = {(P, A): ld(P, A) for P in ("main", "hold") for A in ("pc", "open")}
ANCH = {
    "pc7_10": ("pc", lambda t: t.r15.between(0.07, 0.10)),
    "pc7": ("pc", lambda t: t.r15 >= 0.07),
    "pc5": ("pc", lambda t: t.r15 >= 0.05),
    "open7": ("open", lambda t: t.r15o >= 0.07),
    "open5": ("open", lambda t: t.r15o >= 0.05),
}
TREND = {
    "h200": lambda t: t.c15 > t.hema200,
    "d200": lambda t: t.pc > t.sma200,
    "none": lambda t: t.c15 > 0,
}
VOL = {"any": lambda t: t.c15 > 0, "vol2x": lambda t: t.vratio >= 2}


def book(t):
    t = t.sort_values(["d", "ei"]).groupby("d").head(5)
    return t.groupby("d").agg(R=("R", "sum"), R20=("R_s20", "sum"), n=("R", "size"))


rows, books = [], {}
for an, tr_, en, vo in itertools.product(ANCH, TREND, ["brk", "ema", "gap"], VOL):
    src, af = ANCH[an]
    rec = dict(anchor=an, trend=tr_, entry=en, vol=vo)
    for P in ("main", "hold"):
        t = T[(P, src)]
        m = af(t) & TREND[tr_](t) & VOL[vo](t) & (t.entry == en) & t.wick_ok & t.rr_ok & t.circ_ok
        d = book(t[m])
        books[(an, tr_, en, vo, P)] = d
        rec.update(
            {
                f"{P}_days": len(d),
                f"{P}_trades": int(d.n.sum()),
                f"{P}_Rs": round(d.R.sum() * 1e4),
                f"{P}_Rs20": round(d.R20.sum() * 1e4),
                f"{P}_win": round((d.R > 0).mean() * 100) if len(d) else np.nan,
                f"{P}_t": round(d.R.mean() / d.R.std() * np.sqrt(len(d)), 2)
                if len(d) > 2
                else np.nan,
            }
        )
    rows.append(rec)
o = pd.DataFrame(rows)
o.to_csv("data/r100_grid.csv", index=False)
print(
    "configs",
    len(o),
    "| profitable main",
    int((o.main_Rs > 0).sum()),
    "| holdout",
    int((o.hold_Rs > 0).sum()),
    "| BOTH",
    int(((o.main_Rs > 0) & (o.hold_Rs > 0)).sum()),
    "| both at 0.2% slip",
    int(((o.main_Rs20 > 0) & (o.hold_Rs20 > 0)).sum()),
)
print("\nBy trend filter (sum over configs):")
print(o.groupby("trend")[["main_trades", "main_Rs", "hold_trades", "hold_Rs"]].sum().to_string())
print("\nBy anchor:")
print(o.groupby("anchor")[["main_trades", "main_Rs", "hold_trades", "hold_Rs"]].sum().to_string())
print("\nBy entry:")
print(o.groupby("entry")[["main_trades", "main_Rs", "hold_trades", "hold_Rs"]].sum().to_string())
o["tot"] = o.main_Rs + o.hold_Rs
print("\nALL CONFIGS, sorted by total:")
print(o.sort_values("tot", ascending=False).to_string(index=False))
both = o[
    (o.main_Rs > 0) & (o.hold_Rs > 0) & (o.main_trades >= 15) & (o.hold_trades >= 15)
].sort_values("tot", ascending=False)
for _, r in both.head(3).iterrows():
    print(f"\n### {r.anchor} | {r.trend} | {r.entry} | {r.vol}")
    d = pd.concat(
        [
            books[(r.anchor, r.trend, r.entry, r.vol, "hold")],
            books[(r.anchor, r.trend, r.entry, r.vol, "main")],
        ]
    )
    d["m"] = d.index.to_period("M")
    print(
        d.groupby("m")
        .agg(days=("R", "size"), trades=("n", "sum"), net_Rs=("R", "sum"))
        .assign(net_Rs=lambda x: (x.net_Rs * 1e4).round(0))
        .to_string()
    )
print("R100_FINISHED")
