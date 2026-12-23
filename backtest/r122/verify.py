"""Independent accounting, cohort and cross-file checks on the frozen R122 run."""

import csv
import sys
from collections import defaultdict
from pathlib import Path

import duckdb

db = duckdb.connect(sys.argv[1], read_only=True)
folder = Path(sys.argv[2])


def read(name):
    with (folder / name).open() as stream:
        return list(csv.DictReader(stream))


grid = read("grid.csv")
coverage = read("coverage.csv")
if not (len(coverage) == 60 and sum(r["full"] == "True" for r in coverage) == 47):
    raise ValueError("Failed check for coverage")
if not (len(grid) == 992):
    raise ValueError("Failed check for row count")


def key(r):
    return r["entry"], r["exit"], r["one_slot"]


monthly = defaultdict(float)
daily = defaultdict(float)
for r in read("months.csv"):
    monthly[r["sample"], key(r)] += float(r["net10"])
for r in read("daily.csv"):
    daily[key(r)] += float(r["net10"])
for r in grid:
    net = float(r["net10"])
    if not (abs(net - monthly[r["sample"], key(r)]) < 0.01):
        raise ValueError("Failed check for monthly sum")
    if r["sample"] == "paired":
        if not (abs(net - daily[key(r)]) < 0.01):
            raise ValueError("Failed check for daily sum")
    if not (abs(float(r["gross"]) - float(r["charges10"]) - float(r["slippage10"]) - net) < 0.01):
        raise ValueError("Failed check for net cost decomposition")
    series = [float(r[f"net{i}"]) for i in (0, 1, 2, 5, 10, 15)]
    if not (all(x > y for x, y in zip(series[:-1], series[1:], strict=True))):
        raise ValueError("Failed check for slippage ordering")
    if not (abs(float(r["first10"]) + float(r["last10"]) - net) < 0.01):
        raise ValueError("Failed check for split totals")


def leg_cost(value, buy):
    commission = min(20, value * 3 / 10000)
    levies = value * (307 / 10000000 + 1 / 1000000 + 1 / 1000000000)
    tax = value * (3 / 100000 if buy else 25 / 100000)
    return (commission + levies) * 1.18 + tax


total = 0
trades = db.execute("select side,qty,price,px,pnl from journal where pnl is not null").fetchall()
if not (len(trades) == 585):
    raise ValueError("Failed check for journal count")
for side, qty, opening, closing, pnl in trades:
    buy, sell = (opening, closing) if side == "LONG" else (closing, opening)
    if not (abs(pnl - qty * (sell - buy)) < 0.01):
        raise ValueError("Failed check for fill reconciliation")
    buy *= qty * 1.001
    sell *= qty * 0.999
    total += sell - buy - leg_cost(buy, True) - leg_cost(sell, False)
base = next(r for r in grid if r["sample"] == "journal" and key(r) == ("all", "recorded", "0"))
if not (abs(float(base["net10"]) - total) < 0.01):
    raise ValueError("Failed check for independent leg charges")
print(
    "Verified gross, independent leg costs, coverage, six slippage levels, daily and monthly totals."
)
