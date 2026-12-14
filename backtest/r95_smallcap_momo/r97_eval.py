# ruff: noqa  -- one-off research script, kept as run
"""R97 - pre-registered grid on open-anchored first-15m movers. usage: r97_eval.py
Chooses on main (IS < 2025-12-12, VAL after), then evaluates EVERY config once on holdout (2022-03..2024-10).
Book: max 5 new positions/day, earliest entry first, Rs10k risk, costs + 0.10%/side slip (R), 0.20% (R_s20)."""

import itertools

import duckdb
import numpy as np
import pandas as pd

CAP = 5


def load(P):
    ev = duckdb.sql(f"SELECT * FROM read_parquet('data/events_feat_{P}.parquet')").df()
    ev["d"] = pd.to_datetime(ev.d)
    ev["k"] = np.arange(len(ev))
    tr = duckdb.sql(
        f"SELECT k, entry, stop, exit, ei, R, R_s20 FROM read_parquet('data/trades_{P}.parquet')"
    ).df()
    return ev, tr.merge(ev[["k", "d", "symbol", "gap", "r15o", "tape15"]], on="k")


ev_m, tr_m = load("maino")
ev_h, tr_h = load("holdo")
thr_tape = ev_m[ev_m.d < "2025-12-12"].groupby("d").tape15.first().quantile(0.7)
print(
    f"events main {len(ev_m)} hold {len(ev_h)}; tape gate (IS 70th pct of median open->09:30 move) = {thr_tape * 100:.2f}%"
)
GRID = list(
    itertools.product(
        [0.03, 0.05, 0.07],
        ["any", "small"],
        ["orb15", "newhigh10", "vwapdip", "ema9dip"],
        ["low15", "vwap0.5"],
        ["r2", "ema9", "time"],
        ["none", "tape"],
    )
)


def days(tr, g):
    th, gp, en, st, ex, gate = g
    m = (tr.r15o >= th) & (tr.entry == en) & (tr.stop == st) & (tr.exit == ex)
    if gp == "small":
        m &= tr.gap.abs() < 0.02
    if gate == "tape":
        m &= tr.tape15 >= thr_tape
    t = tr[m].sort_values(["d", "ei"]).groupby("d").head(CAP)
    return t.groupby("d").agg(R=("R", "sum"), R20=("R_s20", "sum"), n=("R", "size"))


def st(x):
    if len(x) < 2:
        return (len(x), np.nan, np.nan, np.nan, 0)
    return (
        len(x),
        x.R.mean(),
        x.R.mean() / x.R.std() * np.sqrt(len(x)),
        x.R20.sum() * 1e4,
        int(x.n.sum()),
    )


rows = []
for g in GRID:
    dm = days(tr_m, g)
    dh = days(tr_h, g)
    a = st(dm[dm.index < "2025-12-12"])
    b = st(dm[dm.index >= "2025-12-12"])
    c = st(dh)
    rows.append(
        dict(
            thr=g[0],
            gap=g[1],
            entry=g[2],
            stop=g[3],
            exit=g[4],
            gate=g[5],
            is_days=a[0],
            is_R=a[1],
            is_t=a[2],
            val_days=b[0],
            val_R=b[1],
            val_t=b[2],
            main_Rs=(dm.R.sum() * 1e4),
            main_Rs20=a[3] + b[3],
            ho_days=c[0],
            ho_trades=c[4],
            ho_R=c[1],
            ho_t=c[2],
            ho_Rs=(dh.R.sum() * 1e4),
            ho_Rs20=c[3],
        )
    )
o = pd.DataFrame(rows)
o.to_csv("data/r97_grid.csv", index=False)
pd.set_option("display.width", 260)
ok = o[(o.is_R > 0) & (o.val_R > 0) & (o.is_days >= 15) & (o.val_days >= 15)].copy()
ok["score"] = ok[["is_t", "val_t"]].min(axis=1)
print(f"\nconfigs {len(o)}; positive in both main halves: {len(ok)}")
print(
    "ALL configs on holdout: positive",
    int((o.ho_R > 0).sum()),
    "of",
    int(o.ho_R.notna().sum()),
    " | among main-survivors:",
    int((ok.ho_R > 0).sum()),
    "of",
    len(ok),
)
print("\nTOP 15 by main score (holdout shown alongside, chosen WITHOUT looking at it):")
print(ok.sort_values("score", ascending=False).head(15).round(3).to_string(index=False))
best = ok.sort_values("score", ascending=False).iloc[0] if len(ok) else None
if best is not None:
    g = tuple(best[["thr", "gap", "entry", "stop", "exit", "gate"]])
    print("\nPRE-CHOSEN:", g)
    for name, tr in (("main", tr_m), ("hold", tr_h)):
        d = days(tr, g)
        d["m"] = d.index.to_period("M")
        print(
            f"\n{name}: days {len(d)} trades {int(d.n.sum())} Rs {d.R.sum() * 1e4:,.0f} @0.2% {d.R20.sum() * 1e4:,.0f} green {(d.R > 0).mean() * 100:.0f}%"
        )
        print(
            d.groupby("m")
            .agg(days=("R", "size"), trades=("n", "sum"), net_Rs=("R", "sum"))
            .assign(net_Rs=lambda x: (x.net_Rs * 1e4).round(0))
            .to_string()
        )
print("R97_FINISHED")
