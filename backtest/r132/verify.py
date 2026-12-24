"""Independent scalar execution for selection and exploratory portfolio."""

import sys
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
from study import account, bank, dates, late, out, p, shorts, u


def picks(rule, signals):
    return (
        u.loc[signals[(signals.rule == rule) & (signals["rank"] == 0)].id]
        .reset_index()
        .set_index("dt")
    )


early = picks("bounce_0.03_rv", p)
second = picks("recover_rv", late)
fit = picks("recover_v5", late)
combo = pd.concat([early, second[~second.index.isin(early.index)]]).sort_index()
keys = pd.concat([combo, fit]).reset_index().drop_duplicates("id")
frames = []
for db, first, last in [
    ("backtest/redbar_fno_2021/bars.duckdb", 2021, 2023),
    ("db/historify_pre_restore_20261212.duckdb", 2024, 2026),
]:
    with duckdb.connect(str(Path(sys.argv[3]) / db), read_only=True) as d:
        d.execute("set threads=4")
        d.register("chosen", keys[keys.dt.dt.year.between(first, last)])
        frames.append(
            d.sql("""select id,cast((timestamp-epoch(dt)-13500)/60 as int) as m,open,high,low,close,volume from market_data join chosen using(symbol)
  where interval='1m' and exchange='NSE' and timestamp between epoch(dt)+13500 and epoch(dt)+35040 order by id,m""").df()
        )
tapes = {i: list(g.itertuples()) for i, g in pd.concat(frames).groupby("id")}


def replay(row, fast, selected, bp, rate, room):
    tape = tapes[row.id]
    first = tape[:5]
    k = 5 if fast else 15
    turn = sum(x.volume * x.close for x in first)
    span = max(x.high for x in first) / min(x.low for x in first) - 1
    signal = tape[k - 1].close
    if tape[k - 1].m != k - 1 or abs(turn - row.v5) > 1:
        raise ValueError("data")
    if fast:
        if signal / min(b.low for b in first) <= 1.03 or row.change >= 0:
            raise ValueError("bounce")
        level = 1 if turn < 5e8 else 2 if span < 0.025 else 5
        sl, tp = 0.015, 0.06
    else:
        if signal <= first[-1].close * 1.01 or row.gap >= -0.01:
            raise ValueError("recovery")
        level = 1 if not row.bull else 5 if row.rv >= 5 else 3
        sl, tp = (0.02, 0.04) if selected else (0.03, 0)
    level = min(level, room)
    size = int(250000 * level / signal)
    buy = sell = paid = received = fees = 0
    start = 315
    peak = 0
    low = float("inf")
    for b in tape:
        if b.m <= k:
            continue
        low = min(low, b.low)
        if k + 6 <= b.m < start:
            if buy:
                entry = paid / buy
                ref = entry if tp else max(peak, entry)
                if b.low <= ref * (1 - sl) or (tp and b.high >= entry * (1 + tp)):
                    start = b.m + 1
                peak = max(peak, b.high)
            continue
        opening = b.m < k + 6
        qty = (
            min(size - buy if opening else buy - sell, int(b.volume * rate))
            if b.high > b.low
            else 0
        )
        value = (
            qty * (b.open + b.high + b.low + b.close) / 4 * (1 + (bp if opening else -bp) / 10000)
        )
        fees += 1.18 * (min(20, 0.0003 * value) + value * 0.000031701) + value * (
            0.00003 if opening else 0.00025
        )
        if opening:
            buy += qty
            paid += value
        else:
            sell += qty
            received += value
            if sell == buy:
                break
    return {
        "symbol": row.symbol,
        "level": level,
        "qty": buy,
        "entry": paid / max(1, buy),
        "net": received - paid - fees,
        "fees": fees,
        "residual": buy - sell,
        "adverse": low * buy - paid - fees,
        "start": start,
        "stage": k,
    }


summary = []
for bp, rate in [(10, 0.025), (10, 0.02), (10, 0.05), (12, 0.025), (15, 0.025), (15, 0.05)]:
    s = account(bp, rate)
    for name, signals in [("selected", fit), ("explore", combo)]:
        ledgers = {}
        for route in ["long", "short", "combined"]:
            longs = {}
            if route != "short":
                for r in signals.itertuples():
                    cap = 5
                    if route == "combined" and s.loc[r.Index, "level"]:
                        if name == "explore" or r.symbol == s.loc[r.Index, "symbol"]:
                            continue
                        cap -= int(s.loc[r.Index, "level"])
                    if cap:
                        longs[r.Index] = replay(
                            r,
                            name == "explore" and r.Index in early.index,
                            name == "selected",
                            bp,
                            rate,
                            cap,
                        )
            pieces = []
            if longs:
                pieces.append(pd.DataFrame.from_dict(longs, orient="index").assign(side="long"))
            if route != "long":
                pieces.append(
                    s[s.level > 0].rename(columns={"cover_min": "start"}).assign(side="short")
                )
            trades = pd.concat(pieces).sort_index()
            day = (
                trades.groupby(level=0)[["level", "net", "fees", "residual", "adverse"]]
                .sum()
                .reindex(dates, fill_value=0)
            )
            if day.level.max() > 5:
                raise ValueError("leverage")
            ledgers[route] = day.net
            if bp == 10 and rate == 0.025:
                trades.to_csv(out / f"{name}_{route}.csv", index_label="date")
            for y, g in day.groupby(day.index.year):
                net = g.net
                eq = 500000 + net.cumsum()
                dd = 100 * (1 - eq / eq.cummax().clip(lower=500000)).max()
                summary.append(
                    {
                        "model": name,
                        "bp": bp,
                        "rate": rate,
                        "route": route,
                        "year": y,
                        "trades": sum(trades.index.year == y),
                        "fees": g.fees.sum(),
                        "net": net.sum(),
                        "roi": net.sum() / 5000,
                        "dd": dd,
                        "green": (net.groupby(net.index.month).sum() > 0).sum(),
                        "residual": g.residual.sum(),
                        "room": (eq - net + g.adverse - 65000 * g.level).min(),
                        "without_best": (net.sum() - net.max()) / 5000,
                    }
                )
        if bp == 10 and rate == 0.025:
            pd.DataFrame(ledgers).groupby(dates.to_period("M")).sum().to_csv(
                out / f"{name}_monthly.csv", index_label="month"
            )
result = pd.DataFrame(summary)
result.to_csv(out / "annual.csv", index=False)
grid = pd.read_csv(out / "grid.csv")
pair = pd.read_csv(out / "pairs.csv")
w = grid[grid.Lfitok & grid.Cfitok & (grid.Lfitn >= 15)].iloc[0]
b = pair[
    (pair.rule == "bounce_0.03_rv")
    & (pair.tier == "selective")
    & (pair.sl == 1.5)
    & (pair.late == "recover_rv")
    & (pair.late_tier == "market")
    & (pair.late_sl == 3)
    & (pair.route == "idle")
].iloc[0]
for r in result[
    (result.bp == 10) & (result.rate == 0.025) & (result.route != "short")
].itertuples():
    line = w if r.model == "selected" else b
    prefix = "C" if r.route == "combined" else "L"
    if (
        abs(line[f"{prefix}r{r.year}"] - r.roi) > 1e-6
        or abs(line[f"{prefix}d{r.year}"] - r.dd) > 1e-6
    ):
        raise ValueError(str(r))
print("Independent annual checks passed")
