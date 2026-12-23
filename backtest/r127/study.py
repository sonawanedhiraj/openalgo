import sys
from pathlib import Path

import numpy as np
import pandas as pd

base = Path(sys.argv[1])
a = (
    pd.concat(pd.read_parquet(f) for f in sorted(base.glob("20??.parquet")))
    .sort_values(["dt", "symbol"])
    .reset_index(drop=True)
)
if (a.n != a.nm).any():
    raise ValueError("duplicate minutes")
g = a.groupby("symbol")
a["prev"] = g.lastpx.shift()
a["trend"] = a.prev / g.lastpx.shift(6) - 1
a["liq"] = g.money.transform(lambda s: s.shift().rolling(10).median())
a["gap"] = a.op / a.prev - 1
a["fresh"] = g.dt.shift().eq(a.dt.map(pd.Series(a.dt.unique(), index=a.dt.unique()).shift()))
years = list(range(2021, 2027))


def simulate(t, side, slots, bps=10, mult=2, fixed=False):
    cash = 1e6
    result = {}
    log = []
    for y in years:
        if fixed:
            cash = min(cash, 1e6)
        start = cash
        z = t[t.dt.dt.year == y]
        z = z.dropna(subset=["entry"]).copy()
        if z.ex.isna().any():
            if not z.loc[z.ex.isna(), "dt"].eq("2021-02-24").all():
                return None, None
            z["ex"] = z.ex.fillna(z.entry * (1 - side * 0.1))
        e = z.entry.to_numpy() * (1 + side * bps / 10000)
        x = z.ex.to_numpy() * (1 - side * bps / 10000)
        budget = start * mult / slots
        if fixed:
            budget = np.minimum(budget, z.v5.to_numpy() * 0.01)
        qty = np.floor(budget / z.signal.to_numpy())
        buy, sell = (e * qty, x * qty) if side == 1 else (x * qty, e * qty)
        fee = (
            (
                np.minimum(20, buy * 0.0003)
                + np.minimum(20, sell * 0.0003)
                + (buy + sell) * 0.000031701
            )
            * 1.18
            + sell * 0.00025
            + buy * 0.00003
        )
        pnl = sell - buy - fee
        u = z.assign(qty=qty, fee=fee, pnl=pnl)
        daily = u.groupby("dt").pnl.sum()
        if len(daily) and start + min(0, (daily.cumsum() - daily).min()) < start * mult * 0.26:
            result["failed"] = y
            break
        cash += pnl.sum()
        result[str(y)] = round(100 * (pnl.sum() / (1e6 if fixed else start)), 4)
        result["n" + str(y)] = len(z)
        log.append(u)
    return result, pd.concat(log) if log else None


def signals():
    for k in (5, 15, 45):
        a["signal"] = a[f"c{k}"]
        a["entry"] = a[f"e{k}"]
        a["vol"] = a[f"v{k}"]
        a["rv"] = a.vol / g.vol.transform(lambda s: s.shift().rolling(10).median())
        a["move"] = a.signal / a.op - 1
        a["wick"] = a[f"h{k}"] / a.signal - 1
        a["change"] = a.signal / a.prev - 1
        b = a[
            (a.dt.dt.year >= 2021)
            & a.fresh
            & (a.signal >= 100)
            & (a.liq >= 1e9)
            & (a.vol >= 2e8)
            & (a.gap.abs() < 0.06)
            & (a.change.abs() < 0.075)
            & (a[f"n{k}"] == k)
        ].copy()
        for rule, mask, score in [
            ("fade_gap", (b.gap > 0.01) & (b.move < -0.003), b.gap),
            ("failed_high", (b.trend > 0) & (b.move < 0) & (b.wick > 0.012), b.wick),
            ("red", (b.trend > 0) & (b.move < -0.005) & (b.liq >= 5e9), b.vol),
            ("surge", (b.move > 0.008) & (b.rv > 3), b.rv),
            ("drop", (b.move < -0.008) & (b.rv > 3), b.rv),
            ("breakout", (b.change > 0.02) & (b.move > 0.003), b.change),
            ("breakdown", (b.change < -0.02) & (b.move < -0.003), -b.change),
            ("recover", (b.gap < -0.01) & (b.move > 0.003), -b.gap),
            ("exhaust", (b.trend > 0.05) & (b.move < -0.005), b.trend),
            ("spike", (b.wick > 0.015) & (b.change > 0), b.rv),
        ]:
            z = b.assign(score=score)[mask & (b.dt.dt.weekday < 5)].sort_values(
                ["dt", "score", "symbol"], ascending=[True, False, True]
            )
            for slots in (1, 3):
                t = z.groupby("dt").head(slots)
                for side in (-1, 1):
                    yield f"{rule}_{k}_{slots}_{side}", t, side, slots


def gap_variants(eligible=False):
    a["vol"] = a.v5
    a["signal"] = a.c5
    a["entry"] = a.e5
    a["move"] = a.signal / a.op - 1
    a["change"] = a.signal / a.prev - 1
    b = a[
        (a.dt.dt.year >= 2021)
        & a.fresh
        & (a.signal >= 100)
        & (a.liq >= 1e9)
        & (a.v5 >= 2e8)
        & (a.gap < 0.06)
        & (a.change.abs() < 0.075)
        & (a.n5 == 5)
        & (a.dt.dt.weekday < 5)
    ]
    if eligible:
        b = b[b.eligible]
    for gap in [0.005, 0.01, 0.015, 0.02]:
        for red in [0, 0.003, 0.006, 0.009]:
            for rank in ["gap", "v5", "move"]:
                z = b[(b.gap > gap) & (b.move < -red)].sort_values(
                    ["dt", rank, "symbol"], ascending=[True, rank == "move", True]
                )
                yield f"gap{gap}_red{red}_{rank}", z.drop_duplicates("dt"), -1, 1


rows = []
for name, t, side, slots in signals():
    r, _ = simulate(t, side, slots)
    if r:
        rows.append(dict(name=name, **r))
grid = pd.DataFrame(rows)
train = ["2021", "2022", "2023"]
grid["floor"] = grid[train].min(axis=1)
grid = grid.sort_values("floor", ascending=False)
grid.to_csv(base / "grid.csv", index=False)
valid = grid[grid.failed.isna() & (grid[["n" + y for y in train]].min(axis=1) >= 30)]
print(valid.head(6).to_string(index=False))
print(len(grid))
print("pass", sum((grid[[str(y) for y in years[:-1]]] > 30).all(axis=1)))
other = []
for name, t, side, slots in gap_variants():
    for mul in [2, 3]:
        r, u = simulate(t, side, slots, 10, mul)
        other.append(dict(name=name, mul=mul, **r))
v = pd.DataFrame(other)
v["worst"] = v[list(map(str, years[:-1]))].min(axis=1, skipna=False).where(v.failed.isna())
v = v.sort_values("worst", ascending=False)
print(v.head(4).to_string(index=False))
v.to_csv(base / "explore.csv", index=False)
best = valid.iloc[0]["name"]
for name, t, side, slots in signals():
    if name == best:
        stress = []
        for bp in [0, 5, 10, 15]:
            for mul in [1, 2]:
                r, u = simulate(t, side, slots, bp, mul)
                if "failed" not in r:
                    stress.append(dict(bp=bp, multiple=mul, **r))
                    if bp == 10 and mul == 2:
                        u.to_csv(base / "ledger.csv", index=False)
        print(pd.DataFrame(stress)[["bp", "multiple", *map(str, years)]])
        pd.DataFrame(stress).to_csv(base / "stress.csv", index=False)
        break
check = []
for name, t, side, slots in gap_variants():
    if name.startswith("gap0.015_") and name.endswith("_v5"):
        for mul in [1, 1.5, 2, 2.5]:
            for bp in [5, 10, 15, 20]:
                r, u = simulate(t, side, slots, bp, mul, True)
                check.append(dict(name=name, mul=mul, bp=bp, **r))
                if bp == 10 and mul == 2 and "failed" not in r:
                    u.to_csv(base / f"{name}.csv", index=False)
pd.DataFrame(check).to_csv(base / "fixed.csv", index=False)

import duckdb

fo = duckdb.sql(
    f"""select distinct symbol,date as prevdt from '{Path(sys.argv[2]).as_posix()}/backtest/r85_options/data/fo_20*.parquet' where kind='FUT' and contracts>0"""
).df()
print(fo.prevdt.max())
a["prevdt"] = g.dt.shift()
a["eligible"] = (
    a[["symbol", "prevdt"]].merge(fo.assign(hit=True), how="left").hit.eq(True).to_numpy()
)
for name, t, side, slots in gap_variants(True):
    if name.endswith("_v5") and "gap0.015_" in name:
        t = t[t.dt <= "2026-11-13"]
        r, u = simulate(t, side, slots, 10, 1, True)
        print(name, r)
        if u is not None:
            u.to_csv(base / f"fo_{name}.csv", index=False)
