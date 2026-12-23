import sys
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

root = Path(sys.argv[1])
base = Path(sys.argv[2])
prefix = sys.argv[3] if len(sys.argv) > 3 else ""
trades = pd.read_csv(base / (prefix + "gap0.015_red0.009_v5.csv"), parse_dates=["dt"])
bars = []
for db, lo, hi in [
    ("backtest/redbar_fno_2021/bars.duckdb", 2021, 2023),
    ("db/historify_pre_restore_20261212.duckdb", 2024, 2026),
]:
    d = duckdb.connect(str(root / db), read_only=True)
    d.execute("set threads=4")
    keys = trades[trades.dt.dt.year.between(lo, hi)][["symbol", "dt"]]
    d.register("chosen", keys)
    bars.append(
        d.sql("""select symbol,dt,(timestamp-epoch(dt)-13500)/60 as m,open,high,low,close,volume from market_data join chosen using(symbol)
 where interval='1m' and exchange='NSE' and timestamp between epoch(dt)+13500 and epoch(dt)+21540+13500
 order by dt,m""").df()
    )
    d.close()
b = pd.concat(bars)
rows = []
sizes = []
cash = 1e6
year = None
for t in trades.itertuples():
    if year != t.dt.year:
        year = t.dt.year
        cash = min(cash, 1e6)
        budget = cash * (1 if prefix else 2)
    cash += t.pnl
    z = b[b.dt == t.dt].set_index("m")

    def verify(ok, t=t):
        if not ok:
            raise ValueError(str(t.dt))

    verify(
        len(z.loc[:4]) == 5
        and z.loc[0, "open"] == t.op
        and z.loc[4, "close"] == t.signal
        and abs(z.loc[:4, "close"] @ z.loc[:4, "volume"] - t.v5) < 1
    )
    verify(t.op / t.prev > 1.015 and t.signal / t.op < 0.991 and t.qty == int(budget / t.signal))
    verify(z.loc[6, "open"] == t.entry and z.loc[355, "open"] == t.ex)

    def replay(e, x, q):
        sale = e * q * 0.999
        buy = x * q * 1.001
        return (
            sale - buy - 1.18 * (40 + 0.000031701 * (sale + buy)) - 0.00025 * sale - 0.00003 * buy
        )

    verify(abs(replay(t.entry, t.ex, t.qty) - t.pnl) < 0.01)

    def execute(first, q, length=5, z=z):
        cost = 0
        fees = 0
        for bar in z.loc[first : first + length - 1].itertuples():
            fill = min(q, int(0.05 * bar.volume)) if bar.high > bar.low else 0
            fees += min(20, 0.0003 * fill * bar.open)
            cost += fill * bar.open
            q -= fill
        return cost, q, fees

    e, left, _ = execute(6, t.qty)
    actual = t.qty - left
    x, unfilled, _ = execute(355, actual)
    slow = replay(e / actual, (x + unfilled * t.ex * 1.1) / actual, actual) if actual else 0
    for capital, multiple in [
        (c, m) for c in [100000, 200000, 500000, 1000000] for m in [2, 2.25, 2.4]
    ]:
        size = int(multiple * capital / t.signal)
        val, miss, f1 = execute(6, size)
        qty = size - miss
        paid, rem, f2 = execute(340, qty, 20)
        net = (
            replay(val / qty, (paid + rem * t.ex * 1.1) / qty, qty)
            - 1.18 * (f1 + f2 + 20 * (rem > 0) - 40)
            if qty
            else 0
        )
        if (rem or miss) and capital == 100000 and multiple == 2:
            print(t.symbol, t.dt, rem, z.loc[340:359, "volume"].sum(), t.entry, t.ex)
        sizes.append(
            [
                capital,
                multiple,
                t.dt.year,
                net / capital * 100,
                rem > 0,
                (val / qty * 0.999 - z.loc[6:359, "high"].max()) * qty / capital * 100
                if qty
                else 0,
            ]
        )
    rows.append(
        [
            t.dt,
            t.pnl,
            t.fee,
            t.qty / max(1, z.loc[6, "volume"]),
            t.qty / max(1, z.loc[355, "volume"]),
            left,
            unfilled,
            slow,
            (t.entry - z.loc[6:354, "high"].max()) * t.qty,
        ]
    )
u = pd.DataFrame(
    rows,
    columns=["dt", "net", "fee", "in_share", "out_share", "missed", "open_qty", "slow", "adverse"],
)
print(u.iloc[0], (u.iloc[:, 3:7] > [0.05, 0.05, 0, 0]).sum())
for y, v in u.groupby(u.dt.dt.year):
    eq = 1e6 + v.net.cumsum()
    peak = eq.cummax().clip(lower=1e6)
    print(
        y,
        len(v),
        round(v.net.sum()),
        round(v.slow.sum()),
        round(v.fee.sum()),
        round((eq / peak - 1).min() * 100, 2),
        round(v.net.max()),
        round((eq - v.net + v.adverse).min()),
    )
print((u.net > 0).mean(), u.net.sum(), u.fee.sum())
u.groupby(u.dt.dt.to_period("M"))[["net", "fee", "slow"]].sum().round(2).to_csv(
    base / (prefix + "monthly.csv")
)

s = pd.DataFrame(sizes, columns=["capital", "multiple", "year", "roi", "residual", "worst"])
s["low"] = s.groupby(["capital", "multiple", "year"]).roi.cumsum() - s.roi + s.worst
s = (
    s.groupby(["capital", "multiple", "year"])
    .agg({"roi": "sum", "residual": "sum", "low": "min"})
    .round(3)
)
print(s.roi.unstack().to_string())
print(s.groupby(level=[0, 1]).agg({"residual": "sum", "low": "min"}))
s.to_csv(base / (prefix + "capacity.csv"))
