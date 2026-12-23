"""Rebuild one-lot ITM1 decisions from individual Dhan files, no replay imports."""

import sys
from pathlib import Path

import numpy as np
import pandas as pd

folder, out = map(Path, sys.argv[1:3])
signals = pd.read_parquet(folder / "signals.parquet").sort_values("date")


def bars_for(r):
    if (
        pd.isna(r.expiry)
        or r.expiry >= pd.Timestamp("2026-12-23")
        or (r.expiry - r.date).days < 8
        or abs(r.s0 / r.signal - 1) > 0.03
        or not r.s1 > r.signal
    ):
        return []
    parts = []
    for path in folder.glob(f"{r.symbol}_{r.date.date()}_*.parquet"):
        q = pd.read_parquet(path)
        if q.empty:
            continue
        if not q.underlying.eq(r.symbol).all():
            raise ValueError(path.name)
        parts.append(q[["ts", "strike", "open", "high", "low", "close", "volume"]])
    if not parts:
        return []
    b = pd.concat(parts)
    b = b[
        (b.ts.dt.normalize() == r.date)
        & (b.volume > 0)
        & (b.low > 0)
        & (b.open >= b.low)
        & (b.high >= b.open)
        & (b.close >= b.low)
        & (b.high >= b.close)
    ]
    b = b.drop_duplicates().drop_duplicates(["ts", "strike"], keep=False).sort_values("ts")
    b["m"] = b.ts.dt.hour * 60 + b.ts.dt.minute - 555
    b = b[b.m.between(0, 359)]
    if r.lot <= 0 or (b.volume % r.lot != 0).any():
        return []
    return list(b[b.strike == r.s1].itertuples())


def replay(r, bars, bp, part):
    before = [b for b in bars if b.m < 5]
    if len(before) < 2 or sum(b.volume for b in before) < 10 * r.lot:
        return None
    limit = before[-1].close * 1.1
    if limit * r.lot * 1.001 > 474975:
        return None
    start = None
    for b in bars:
        if b.high <= b.low or b.volume * part < r.lot:
            continue
        price = (b.low + b.high + b.close + b.open) * 0.25
        if start is None:
            if b.m > 10:
                return None
            if b.m >= 6 and price * (1 + bp * 0.0001) <= limit:
                start = b.m
                paid = price * r.lot * (1 + bp * 0.0001)
        elif b.m >= start + 30:
            sold = price * r.lot * (1 - bp * 0.0001)
            return start, b.m - start - 30, paid, sold
    if start is not None:
        return start, -1, paid, 0
    return None


def summarize(s):
    rows = []
    for y, x in s.groupby(s.index.year):
        bal = 500000
        peak = bal
        dd = 0
        for v in x:
            bal += v
            peak = max(peak, bal)
            dd = max(dd, 1 - bal / peak)
        rows.append((y, (x != 0).sum(), (x > 0).sum(), x.sum(), x.sum() / 5000, dd * 100))
    return pd.DataFrame(rows, columns=["year", "trades", "wins", "net", "roi", "dd"])


if __name__ == "__main__":
    tables = {}
    for bp, rate in [(75, 0.05), (110, 0.05), (75, 0.025), (50, 0.1)]:
        tables[bp, rate] = pd.read_csv(
            out / f"primary_{bp}_{rate}.csv", parse_dates=["date"]
        ).set_index("date")
    for r in signals.itertuples():
        bars = bars_for(r)
        for (bp, rate), table in tables.items():
            q = table.loc[r.date]
            trade = replay(r, bars, bp, rate)
            net = 0
            if trade:
                minute, delay, u, v = trade
                net = v - u - 47.2 - (u + v) * 0.000356301 * 1.18 - v * 0.0015 - u * 0.00003
                if q.strike != r.s1 or q.minute != minute or q.delay != delay:
                    raise ValueError(str(r.date))
            if not np.allclose(
                [q.cash, q.puts, q.hybrid],
                [r.net, net, r.net if pd.isna(r.expiry) else net],
                atol=0.01,
                rtol=0,
            ):
                raise ValueError(str(r.date))
    annual = []
    for (bp, rate), table in tables.items():
        for name in ["cash", "puts", "hybrid"]:
            annual.append(summarize(table[name]).assign(strategy=name, bps=bp, participation=rate))
    result = pd.concat(annual)
    result.to_csv(out / "annual.csv", index=False)
    print(
        result[(result.bps == 75) & (result.participation == 0.05)].round(2).to_string(index=False)
    )
    base = tables[75, 0.05]
    base[["cash", "puts", "hybrid"]].groupby(base.index.to_period("M")).sum().to_csv(
        out / "monthly.csv"
    )
    print("Reconciled", len(tables) * len(signals), "date/scenario rows")
