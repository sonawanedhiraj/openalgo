"""Replay only after verifying pre-cutoff signal parity."""

import hashlib
import json
import sys
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

old, source, out, root, base = map(Path, sys.argv[1:])
out.mkdir(exist_ok=True)
if (
    hashlib.sha256((old / "risk4.csv").read_bytes()).hexdigest()
    != "ee2b25de7bc9319d0f0cfd4dba3662513be0494625286724e9be37714ac31e0f"  # pragma: allowlist secret  (ledger SHA256)
):
    raise ValueError("lock")
with duckdb.connect(str(root / "db/historify.duckdb"), read_only=True) as db:
    db.execute("set threads=4")
    bars = db.sql(
        """select symbol,to_timestamp(timestamp) at time zone 'UTC' as ts,(timestamp%86400-13500)//60 as m,open,high,low,close,volume from market_data where exchange='NSE' and interval='1m' and timestamp>=epoch(date '2026-12-14') and timestamp<epoch(date '2026-12-24') and timestamp%86400 between 13500 and 35940 and timestamp%60=0"""
    ).df()
    idx = db.sql(
        """select to_timestamp(timestamp+19800) at time zone 'UTC' as d,close from market_data where symbol='NIFTY' and interval='D' and exchange='NSE_INDEX' and timestamp>=epoch(date '2026-12-12') and timestamp<epoch(date '2026-12-24') order by timestamp"""
    ).df()
idx.d = idx.d.dt.normalize()
bars["dt"] = bars.ts.dt.normalize()
if not np.array_equal(bars.ts.dt.hour * 60 + bars.ts.dt.minute, bars.m + 225):
    raise ValueError("clock")
if bars.duplicated(["symbol", "dt", "m"]).any():
    raise ValueError("duplicates")
fresh = duckdb.sql(
    """select symbol,dt,count(*) n,max(open) filter(m=0) op,max(close) filter(m=355) lastpx,sum(close*volume) money,max(close) filter(m=4) c5,max(high) filter(m<5) h5,min(low) filter(m<5) l5,sum(close*volume) filter(m<5) v5,count(*) filter(m<5) n5,max(close) filter(m=14) c15,count(*) filter(m<15) n15 from bars group by symbol,dt"""
).df()
warm = pd.concat(pd.read_parquet(base / f"{y}.parquet") for y in [2025, 2026])
warm = warm[warm.dt <= "2026-12-11"]
a = pd.concat([warm, fresh]).sort_values(["dt", "symbol"]).reset_index(drop=True)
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
index = pd.concat(
    [hist, recent.set_index("d").close.loc["2024-01-01":"2026-12-11"], idx.set_index("d").close]
).sort_index()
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

u = b.loc[sorted(set(p.id) | set(q.index))]


def pick(frame, score, side, stage):
    z = (
        frame.sort_values(["dt", score, "symbol"], ascending=[True, False, True])
        .groupby("dt")
        .head(1)
        .copy()
    )
    z["level"] = (
        np.where(z.bull, np.where(z.rv >= 5, 5, 3), 1)
        if stage == 15
        else np.select([z.v5 < 5e8, z.span < 0.025], [1, 2], 5)
    )
    return z.assign(side=side, stage=stage)


x = (
    pd.concat(
        [
            pick(b[(b.gap > 0.015) & (b.move < -0.009)], "v5", "short", 5),
            pick(b[(b.bounce > 0.03) & (b.change < 0)], "rv", "long", 5),
            pick(u[(u.n15 == 15) & (u.c15 > u.c5 * 1.01) & (u.gap < -0.01)], "rv", "long", 15),
        ]
    )
    .drop_duplicates("dt")
    .sort_values("dt")
    .rename(columns={"dt": "date"})
)
cols = ["date", "symbol", "level", "stage", "side"]
orig = pd.read_csv(old / "original.csv", parse_dates=["date"])
orig.stage = orig.stage.fillna(5)
diff = x[x.date.between("2026-01-01", "2026-12-11")][cols].merge(
    orig[orig.date.dt.year == 2026][cols], how="outer", indicator=True
)
if not diff._merge.eq("both").all():
    raise ValueError(diff[diff._merge != "both"].head(12))
print(
    "matched",
    len(diff),
    "prior roster",
    warm[warm.dt == warm.dt.max()].shape[0],
    "daily index",
    idx.d.tolist(),
)
x = x[x.date > "2026-12-11"].copy()
coverage = (
    fresh.groupby("dt")
    .agg(
        symbols=("symbol", "size"),
        complete15=("n15", lambda x: (x == 15).sum()),
        min_bars=("n", "min"),
        max_bars=("n", "max"),
    )
    .join(a[a.fresh].groupby("dt").size().rename("continuous"))
    .join(b.groupby("dt").size().rename("eligible"))
    .join(x.set_index("date")[cols[1:]])
)
print(coverage.to_string())
coverage.to_csv(out / "sessions.csv")
if x.empty:
    sys.exit()
x[cols].to_csv(out / "original.csv", index=False)
tape = bars.rename(columns={"dt": "date"}).merge(x[["date", "symbol"]])
tape = tape[tape.m < 360]
if not tape.groupby("date").size().eq(360).all():
    raise ValueError("missing minutes")
tape.to_parquet(out / "bars2026.parquet")
sys.argv[1] = str(out)
sys.path.insert(0, str(source.resolve()))
import guard

guard.metrics = lambda z: pd.DataFrame(index=range(len(z)))
from study import bars, fields, t

tapes = {d: list(g.sort_values("m").itertuples()) for d, g in bars.groupby("date")}


def replay(r, case, bp, rate):
    cap, risk, confirm, guard = case
    buy = r.side == "long"
    sign = 1 if buy else -1
    tape = tapes[r.date]
    k = 15 if r.stage == 15 else 5
    stop = 0.03 if k == 15 else 0.015
    target = 0.06 if buy else 0.08
    budget = min(250000 * r.level, 5000 * risk / stop, 1250000 if buy else cap)
    if not buy and r.level == 5 and confirm == "stable" and tape[5].close > tape[4].close * 1.003:
        budget = 0
    desired = int(budget / tape[k - 1].close)
    start = 315
    filled = closed = gross = fees = received = peak = 0
    for b in tape:
        if b.m <= k:
            continue
        adding = b.m <= k + 5 and b.m < start
        if adding or b.m >= start:
            qty = (
                min(int(b.volume * rate), desired - filled if adding else filled - closed)
                if b.high > b.low
                else 0
            )
            sale = buy != adding
            value = (
                qty * (b.open + b.close + b.high + b.low) / 4 * (1 + (-bp if sale else bp) / 10000)
            )
            fees += 1.18 * (min(20, 0.0003 * value) + 0.000031701 * value) + value * (
                0.00025 if sale else 0.00003
            )
            if adding:
                filled += qty
                gross += value
            else:
                received += value
                closed += qty
                if filled == closed:
                    break
                continue
        if not filled:
            continue
        avg = gross / filled
        if adding:
            if guard and sign * (b.close - avg) <= -guard * avg:
                start = b.m + 1
        elif k == 15:
            if b.low <= max(avg, peak) * (1 - stop):
                start = b.m + 1
            peak = max(peak, b.high)
        elif buy:
            if b.low <= avg * (1 - stop) or b.high >= avg * (1 + target):
                start = b.m + 1
        elif b.high >= avg * (1 + stop) or b.low <= avg * (1 - target):
            start = b.m + 1
    mark = (filled - closed) * gross / max(1, filled) * (1 - sign * 0.10)
    return sign * (received + mark - gross) - fees, filled, fees, start, filled - closed


case = (1250000, 4, "stable", 0.01)
for bp in [10, 15, 20]:
    _, z = guard.run(bp, 0.025, [case])
    ledger = pd.concat([t, pd.DataFrame(z[0], columns=fields)], axis=1)
    check = [replay(row, case, bp, 0.025) for row in t.itertuples()]
    np.testing.assert_allclose(
        ledger[["net", "qty", "fee", "start", "left"]], check, atol=0.001, rtol=0
    )
    ledger["exit_minute"] = ledger.start + 555
    ledger["slippage"] = np.where(ledger.side == "long", 1, -1)
    d = ledger.slippage
    paid = ledger.qty * ledger.entry
    ledger["slippage"] = (
        (
            paid / (1 + d * bp / 10000)
            + (paid + d * (ledger.net + ledger.fee)) / (1 - d * bp / 10000)
        )
        * bp
        / 10000
    )
    ledger.to_csv(out / f"ledger{bp}.csv", index=False)
    print(bp, ledger.net.sum(), ledger.fee.sum(), ledger.slippage.sum(), ledger.left.sum())
    if bp == 10:
        print(ledger.round(2).to_string(index=False))
