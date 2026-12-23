"""Independent scalar replay directly from the two DuckDB archives."""

import sys
from pathlib import Path

import duckdb
import pandas as pd

root, out = map(Path, sys.argv[1:3])


def replay(bars, bp, rate, delay):
    first = bars[:5]
    if [b.m for b in first] != list(range(5)):
        raise ValueError("bad opening bars")
    money = sum(b.close * b.volume for b in first)
    spread = max(b.high for b in first) / min(b.low for b in first) - 1
    budget = 250000 if money < 500000000 else 500000 if spread * 100 < 2.5 else 1250000
    desired = int(budget / first[-1].close)
    sold = covered = proceeds = paid = fee = 0
    start = 315
    for bar in bars:
        if bar.m < 6:
            continue
        if 11 <= bar.m < start:
            if sold and (bar.high >= proceeds / sold * 1.015 or bar.low <= proceeds / sold * 0.92):
                start = min(start, bar.m + 1 + delay)
            continue
        if bar.high <= bar.low:
            continue
        short = bar.m <= 10
        shares = min(desired - sold if short else sold - covered, int(bar.volume * rate))
        price = (bar.high + bar.close + bar.low + bar.open) * 0.25
        value = shares * price * (1 + (-bp if short else bp) / 10000)
        fee += 1.18 * (min(20, value * 0.0003) + value * 0.000031701) + value * (
            0.00025 if short else 0.00003
        )
        if short:
            sold += shares
            proceeds += value
        else:
            covered += shares
            paid += value
            if sold == covered:
                break
    if sold != covered:
        raise ValueError("unclosed")
    return sold, start, fee, proceeds - paid - fee


for prefix in ["", "fo_"]:
    ledger = pd.read_csv(out / (prefix + "risk_10_0.025_selected.csv"), parse_dates=["dt"])
    frames = []
    for db, lo, hi in [
        ("backtest/redbar_fno_2021/bars.duckdb", 2021, 2023),
        ("db/historify_pre_restore_20261212.duckdb", 2024, 2026),
    ]:
        with duckdb.connect(str(root / db), read_only=True) as d:
            d.execute("set threads=4")
            d.register("chosen", ledger[ledger.dt.dt.year.between(lo, hi)][["symbol", "dt"]])
            frames.append(
                d.sql("""select symbol,dt,cast((timestamp-epoch(dt)-13500)/60 as int) as m,open,high,low,close,volume from market_data join chosen using(symbol)
   where interval='1m' and exchange='NSE' and timestamp between epoch(dt)+13500 and epoch(dt)+35040 order by dt,m""").df()
            )
    daily = {day: list(frame.itertuples()) for day, frame in pd.concat(frames).groupby("dt")}
    for bp, rate in [(10, 0.025), (10, 0.05), (15, 0.025), (15, 0.05), (12, 0.025), (10, 0.02)]:
        log = pd.read_csv(out / f"{prefix}risk_{bp}_{rate}_selected.csv", parse_dates=["dt"])
        for trade in log.itertuples():
            q, m, fees, net = replay(daily[trade.dt], bp, rate, 0)
            if (
                q != trade.qty
                or m != trade.cover_min
                or abs(net - trade.net) > 0.01
                or abs(fees - trade.fees) > 0.01
            ):
                raise ValueError(str(trade.dt))
        print(prefix, bp, rate, len(log), "verified", flush=True)
    if not prefix:
        delayed = pd.Series({dt: replay(b, 10, 0.025, 1)[-1] for dt, b in daily.items()})
        print("One extra minute", delayed.groupby(delayed.index.year).sum() / 5000)
        delayed.to_csv(out / "delayed.csv")
