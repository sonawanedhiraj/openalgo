"""Independent bar-by-bar replay plus shared-equity checks."""

import sys
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
from study import account, execution, out, p, u

root = Path(sys.argv[3])
rules = ["wick_0.03_rv", "trend_0.02_rv"]
keys = u.loc[p[p.rule.isin(rules)].id.unique()].reset_index()
frames = []
for db, lo, hi in [
    ("backtest/redbar_fno_2021/bars.duckdb", 2021, 2023),
    ("db/historify_pre_restore_20261212.duckdb", 2024, 2026),
]:
    with duckdb.connect(str(root / db), read_only=True) as d:
        d.execute("set threads=4")
        d.register("chosen", keys[keys.dt.dt.year.between(lo, hi)])
        frames.append(
            d.sql("""select id,cast((timestamp-epoch(dt)-13500)/60 as int) as m,open,high,low,close,volume from market_data join chosen using(symbol)
  where interval='1m' and exchange='NSE' and timestamp between epoch(dt)+13500 and epoch(dt)+35040 order by id,m""").df()
        )
tapes = {i: list(b.itertuples()) for i, b in pd.concat(frames).groupby("id")}


def check(i, tp, bp, rate):
    tape = tapes[i]
    opening = tape[:5]
    signal = opening[-1].close
    if signal != u.loc[i, "c5"]:
        raise ValueError("price")
    if tp == 8 and (
        signal / min(b.low for b in opening) <= 1.03
        or (1 + u.loc[i, "gap"]) * (1 + u.loc[i, "move"]) >= 1
    ):
        raise ValueError("bounce")
    bought = sold = cost = paid = received = 0
    start = 315
    for b in tape:
        if b.m < 6:
            continue
        if 11 <= b.m < start:
            if bought and (
                b.low <= paid / bought * 0.975 or b.high >= paid / bought * (1 + tp / 100)
            ):
                start = b.m + 1
            continue
        buy = b.m < 11
        q = (
            min(int(b.volume * rate), int(250000 / signal) - bought if buy else bought - sold)
            if b.high > b.low
            else 0
        )
        value = (
            q * (b.open + b.close + b.low + b.high) / 4 * (1 + (-1 if not buy else 1) * bp / 10000)
        )
        cost += min(0.0003 * value, 20) * 1.18 + value * (
            0.000031701 * 1.18 + (0.00003 if buy else 0.00025)
        )
        if buy:
            bought += q
            paid += value
        else:
            sold += q
            received += value
            if sold == bought:
                break
    return bought, start, bought - sold, received - paid - cost


rows = []
for bp, rate in [(10, 0.025), (10, 0.02), (10, 0.05), (12, 0.025), (15, 0.025), (15, 0.05)]:
    s, dates = account(bp, rate)
    for rule, tp in zip(rules, [8, 4], strict=True):
        _, z = next(execution(1, bp, rate, [(2.5, tp, 315)]))
        led = u.join(z).loc[p[p.rule == rule].id].sort_values("dt")
        for i, r in led.iterrows():
            if not np.allclose(
                check(i, tp, bp, rate), [r.qty, r.start, r.remaining, r.net], atol=0.01, rtol=0
            ):
                raise ValueError(str(i))
        long = led.set_index("dt").reindex(dates).fillna(0)
        if bp == 10 and rate == 0.025:
            led["used"] = ~led.dt.isin(s.index[s.level > 0])
            led.to_csv(out / (rule + ".csv"), index=False)
        daily = pd.DataFrame(index=dates)
        for route in ["long", "short", "combined"]:
            use = (long.qty > 0) & ((route == "long") | ((route == "combined") & (s.level == 0)))
            short = route != "long"
            net = long.net * use + s.net * short
            daily[route] = net
            for year in range(2021, 2027):
                mask = dates.year == year
                m = net[mask]
                bal = 500000 + m.cumsum()
                peak = bal.cummax().clip(lower=500000)
                cushion = (
                    bal
                    - m
                    + ((long.adverse - 65000) * use + (s.adverse - 65000 * s.level) * short)[mask]
                )
                rows.append(
                    {
                        "rule": rule,
                        "bp": bp,
                        "rate": rate,
                        "route": route,
                        "year": year,
                        "trades": (m != 0).sum(),
                        "net": m.sum(),
                        "roi": m.sum() / 5000,
                        "dd": 100 * (1 - bal / peak).max(),
                        "green": (m.groupby(m.index.month).sum() > 0).sum(),
                        "room": cushion.min(),
                        "residual": (long.remaining * use + s.residual * short)[mask].sum(),
                        "without_best": (m.sum() - m.max()) / 5000,
                    }
                )
        if bp == 10 and rate == 0.025:
            daily.to_csv(out / (rule + "_daily.csv"))
            daily.groupby(daily.index.to_period("M")).sum().to_csv(out / (rule + "_monthly.csv"))
result = pd.DataFrame(rows)
result.to_csv(out / "annual.csv", index=False)
print(
    result.groupby(["rule", "bp", "rate", "route"])
    .agg({"roi": "min", "dd": "max", "residual": "sum", "room": "min"})
    .round(2)
)

table = pd.read_csv(out / "grid.csv")
base = result[(result.bp == 10) & (result.rate == 0.025)]
for rule, tp in zip(rules, [8, 4], strict=True):
    for route, tag in [("solo", "long"), ("free", "combined")]:
        line = table[
            (table.rule == rule)
            & (table.level == 1)
            & (table.sl == 2.5)
            & (table.tp == tp)
            & (table.end == 315)
            & (table.route == route)
        ].iloc[0]
        for row in base[(base.rule == rule) & (base.route == tag)].itertuples():
            if (
                abs(line[f"r{row.year}"] - row.roi) > 1e-7
                or abs(line[f"d{row.year}"] - row.dd) > 1e-7
                or row.residual
                or row.room < 0
            ):
                raise ValueError("inconsistent replay")
print("Annual checks passed")
