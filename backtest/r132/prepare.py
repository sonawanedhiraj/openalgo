"""Frozen R127 opening features and fresh minute execution data."""

import json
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

b = b.copy()
sectors = json.loads(
    (
        Path(__file__).resolve().parents[2] / "strategies/intraday_pullback_top2/sector_map.json"
    ).read_text()
)["mapping"]
a["sector"] = a.symbol.map(sectors)
a["peer"] = a.groupby(["dt", "sector"]).change.transform("median")
b["rel"] = b.change - a.peer
hist = (
    pd.read_csv(root / "backtest/redbar_fno_2021/index_daily.csv", parse_dates=["d"])
    .set_index("d")
    .close
)
with duckdb.connect(str(root / "db/historify_pre_restore_20261212.duckdb"), read_only=True) as db:
    recent = db.sql(
        """select to_timestamp(timestamp+19800) at time zone 'UTC' as d,close from market_data where symbol='NIFTY' and interval='D' and exchange='NSE_INDEX' order by timestamp"""
    ).df()
recent.d = recent.d.dt.normalize()
index = pd.concat([hist, recent.set_index("d").close.loc["2024-01-01":]]).sort_index()
b["bull"] = b.dt.map(
    (index > index.rolling(20).mean())
    .reindex(index.index.union(pd.DatetimeIndex(b.dt.unique())))
    .ffill()
    .shift()
)
b["span"] = b.h5 / b.l5 - 1
rules = []
for k in [0.005, 0.01, 0.015, 0.02, 0.025, 0.03]:
    for key, mask in {
        "gap": (b.gap < -k) & (b.move > 0.005),
        "bounce": (b.bounce > k) & (b.change < 0),
        "momentum": (b.move > k) & (b.trend > 0) & (b.rv > 3),
        "relative": (b.rel > k) & (b.move > 0.004),
        "dip": (b.change < -k) & (b.trend > 0.02),
        "flush": (b.move < -k) & (b.rv > 3),
    }.items():
        for score in ["rv", "v5"]:
            z = b[mask].sort_values(["dt", score, "symbol"], ascending=[True, False, True])
            q = z.groupby("dt").head(2)
            rules.extend(
                (f"{key}_{k}_{score}", i, rank) for i, rank in q.groupby("dt").cumcount().items()
            )
# Include leaders on which to test later confirmations, without looking at later prices.
q = b.sort_values(["dt", "v5", "symbol"], ascending=[True, False, True]).groupby("dt").head(4)
p = pd.DataFrame(rules, columns=["rule", "id", "rank"])
p.to_parquet(out / "rules.parquet")
u = (
    b.loc[
        sorted(set(p.id) | set(q.index)),
        [
            "dt",
            "symbol",
            "c5",
            "v5",
            "gap",
            "move",
            "rv",
            "trend",
            "span",
            "bull",
            "change",
            "h5",
            "c15",
            "rel",
        ],
    ]
    .rename_axis("id")
    .reset_index()
)
u.to_parquet(out / "keys.parquet")
print(len(u), len(p), u.bull.isna().sum())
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
