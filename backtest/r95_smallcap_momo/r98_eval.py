# ruff: noqa  -- one-off research script, kept as run
"""R98 eval - pre-registered 144-config grid: candle gain 5/7% x signal time any / before 12:00 x 4 entries x 3 stops x 3 exits.
Book: max 5 new positions/day (earliest entry first). Choose on main (IS < 2025-12-12, VAL after); every config also run once on holdout."""

import itertools

import duckdb
import numpy as np
import pandas as pd

CAP = 5


def load(P):
    ev = (
        duckdb.sql(f"SELECT * FROM read_parquet('data/events_{P}a.parquet')")
        .df()
        .sort_values(["symbol", "d"])
        .reset_index(drop=True)
    )
    ev["d"] = pd.to_datetime(ev.d)
    ev["k"] = np.arange(len(ev))
    tr = duckdb.sql(f"SELECT * FROM read_parquet('data/trades_{P}a.parquet')").df()
    return tr.merge(ev[["k", "d", "symbol", "sb", "sgain"]], on="k")


tm, th_ = load("main"), load("hold")
GRID = list(
    itertools.product(
        [0.05, 0.07],
        ["any", "pre12"],
        ["next", "brk", "vwapdip", "ema9dip"],
        ["sigLow", "sigMid", "vwap0.5"],
        ["time", "r2", "ema9"],
    )
)


def days(tr, g):
    thr, tw, en, st, ex = g
    m = (tr.sgain >= thr) & (tr.entry == en) & (tr.stop == st) & (tr.exit == ex)
    if tw == "pre12":
        m &= tr.sb <= 10
    t = tr[m].sort_values(["d", "ei"]).groupby("d").head(CAP)
    return t.groupby("d").agg(R=("R", "sum"), R20=("R_s20", "sum"), n=("R", "size"))


def st(x):
    return (
        len(x),
        x.R.mean() if len(x) else np.nan,
        x.R.mean() / x.R.std() * np.sqrt(len(x)) if len(x) > 2 else np.nan,
    )


rows = []
for g in GRID:
    dm, dh = days(tm, g), days(th_, g)
    a, b, c = st(dm[dm.index < "2025-12-12"]), st(dm[dm.index >= "2025-12-12"]), st(dh)
    rows.append(
        dict(
            thr=g[0],
            time=g[1],
            entry=g[2],
            stop=g[3],
            exit=g[4],
            is_days=a[0],
            is_R=a[1],
            is_t=a[2],
            val_days=b[0],
            val_R=b[1],
            val_t=b[2],
            main_Rs=dm.R.sum() * 1e4,
            main_Rs20=dm.R20.sum() * 1e4,
            ho_days=c[0],
            ho_trades=int(dh.n.sum()),
            ho_R=c[1],
            ho_t=c[2],
            ho_Rs=dh.R.sum() * 1e4,
            ho_Rs20=dh.R20.sum() * 1e4,
        )
    )
o = pd.DataFrame(rows)
o.to_csv("data/r98_grid.csv", index=False)
pd.set_option("display.width", 260)
ok = o[(o.is_R > 0) & (o.val_R > 0) & (o.is_days >= 15) & (o.val_days >= 15)].copy()
ok["score"] = ok[["is_t", "val_t"]].min(axis=1)
print(
    f"configs {len(o)}; positive both main halves {len(ok)}; holdout positive: all {int((o.ho_R > 0).sum())}/{len(o)}, survivors {int((ok.ho_R > 0).sum())}/{len(ok)}"
)
print(
    o.groupby(["entry"])
    .apply(
        lambda x: pd.Series({"main_pos": (x.main_Rs > 0).mean(), "ho_pos": (x.ho_Rs > 0).mean()})
    )
    .round(2)
    .to_string()
)
print(ok.sort_values("score", ascending=False).head(15).round(3).to_string(index=False))
if len(ok):
    best = ok.sort_values("score", ascending=False).iloc[0]
    g = tuple(best[["thr", "time", "entry", "stop", "exit"]])
    print("\nPRE-CHOSEN:", g)
    for name, tr in (("main", tm), ("hold", th_)):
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
print("R98_FINISHED")
