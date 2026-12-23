"""Frozen R127 opening features and fresh minute execution data."""

import sys
from pathlib import Path

import duckdb
import pandas as pd

root, base, out = map(Path, sys.argv[1:])
out.mkdir(exist_ok=True, parents=True)
a = (
    pd.concat(pd.read_parquet(f) for f in sorted(base.glob("20??.parquet")))
    .sort_values(["dt", "symbol"])
    .reset_index(drop=True)
)
g = a.groupby("symbol")
a["prev"] = g.lastpx.shift()
a["trend"] = a.prev / g.lastpx.shift(6) - 1
a["liq"] = g.money.transform(lambda s: s.shift().rolling(10).median())
a["rv"] = a.v5 / g.v5.transform(lambda s: s.shift().rolling(10).median())
a["gap"] = a.op / a.prev - 1
a["move"] = a.c5 / a.op - 1
a["change"] = a.c5 / a.prev - 1
a["bounce"] = a.c5 / a.l5 - 1
a["fresh"] = g.dt.shift().eq(a.dt.map(pd.Series(a.dt.unique(), index=a.dt.unique()).shift()))
b = a[
    (a.dt.dt.year >= 2021)
    & (a.dt.dt.weekday < 5)
    & a.fresh
    & (a.c5 >= 100)
    & (a.liq >= 1e9)
    & (a.v5 >= 2e8)
    & (a.n5 == 5)
    & (a.gap.abs() < 0.06)
    & (a.change.abs() < 0.075)
]
rules = {}
for k in [0.01, 0.015, 0.02, 0.03]:
    for key, mask in {
        "reversal": (b.gap < -k) & (b.move > 0.005),
        "mirror": (b.gap < -k) & (b.move > 0.009),
        "breakout": (b.change > k) & (b.move > 0.007) & (b.rv > 3),
        "flush": (b.change < -k) & (b.move < -0.005) & (b.rv > 3),
        "wick": (b.bounce > k) & (b.change < 0),
        "trend": (b.trend > 0) & (b.move > k) & (b.gap.abs() < 0.01),
        "dip": (b.trend > 0.03) & (b.change < -k),
        "news": (b.gap > k) & (b.move > 0.003) & (b.rv > 5),
    }.items():
        for score in ["v5", "rv"]:
            z = b[mask].sort_values(["dt", score, "symbol"], ascending=[True, False, True])
            rules[f"{key}_{k}_{score}"] = z.drop_duplicates("dt").index
p = pd.DataFrame([(name, i) for name, ids in rules.items() for i in ids], columns=["rule", "id"])
p.to_parquet(out / "rules.parquet")
u = (
    b.loc[sorted(p.id.unique()), ["dt", "symbol", "c5", "v5", "gap", "move", "rv", "trend"]]
    .rename_axis("id")
    .reset_index()
)
u.to_parquet(out / "keys.parquet")
print(len(u), len(p))
for db, lo, hi in [
    ("backtest/redbar_fno_2021/bars.duckdb", 2021, 2023),
    ("db/historify_pre_restore_20261212.duckdb", 2024, 2026),
]:
    with duckdb.connect(str(root / db), read_only=True) as d:
        d.execute("set threads=4")
        d.register("chosen", u[u.dt.dt.year.between(lo, hi)])
        d.sql("""select id,cast((timestamp-epoch(dt)-13500)/60 as int) as m,open,high,low,close,volume from market_data join chosen using(symbol)
  where interval='1m' and exchange='NSE' and timestamp between epoch(dt)+13500 and epoch(dt)+35040""").write_parquet(
            str(out / f"bars{lo}.parquet")
        )
