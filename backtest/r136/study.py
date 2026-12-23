"""R136. Execute fixed signals from R133 and R135 against their minute tapes."""

import sys
from pathlib import Path

import numpy as np
import pandas as pd

old, new, out = map(Path, sys.argv[1:])
out.mkdir(exist_ok=True)
cols = ["date", "symbol", "side", "level", "stage"]
t = pd.concat(
    [pd.read_csv(p / "original.csv", usecols=cols, parse_dates=["date"]) for p in (old, new)],
    ignore_index=True,
)
bars = pd.concat(pd.read_parquet(p) for d in (old, new) for p in sorted(d.glob("bars*.parquet")))
tapes = {
    (d, s): list(g.sort_values("m").itertuples()) for (d, s), g in bars.groupby(["date", "symbol"])
}
ref = pd.concat(
    [pd.read_csv(p, parse_dates=["date"]) for p in (old / "risk4.csv", new / "ledger10.csv")],
    ignore_index=True,
)
if (
    not t[["date", "symbol", "side"]].equals(ref[["date", "symbol", "side"]])
    or not t.date.is_monotonic_increasing
):
    raise ValueError("signals")
if bars.duplicated(["date", "symbol", "m"]).any():
    raise ValueError("tape")


def fill(r, equity, risk, bp, rate, delay):
    buy = r.side == "long"
    sign = 1 if buy else -1
    tape = tapes[r.date, r.symbol]
    marks = {b.m: b.close for b in tape[:16]}
    k = 15 if r.stage == 15 else 5
    stop = 0.03 if k == 15 else 0.015
    target = 0.06 if buy else 0.08
    budget = min(0.5 * r.level, risk / stop) * equity
    if not buy and r.level == 5 and marks[5] > marks[4] * 1.003:
        budget = 0
    desired = int(budget / marks[k - 1])
    start = 315
    filled = closed = gross = fees = received = peak = slip = adverse = 0
    for b in tape:
        if b.m <= k + delay:
            continue
        adding = b.m <= k + delay + 5 and b.m < start
        if adding or b.m >= start:
            qty = (
                min(int(b.volume * rate), desired - filled if adding else filled - closed)
                if b.high > b.low
                else 0
            )
            sale = buy != adding
            raw = qty * (b.open + b.close + b.high + b.low) / 4
            slip += raw * bp / 10000
            value = raw * (1 + (-bp if sale else bp) / 10000)
            fees += 1.18 * (min(20, 0.0003 * value) + 0.000031701 * value) + value * (
                0.00025 if sale else 0.00003
            )
            if adding:
                filled += qty
                gross += value
            else:
                received += value
                closed += qty
        if not filled:
            if b.m >= k + delay + 5:
                break
            continue
        avg = gross / filled
        adverse = min(
            adverse,
            sign * (received + (filled - closed) * (b.low if buy else b.high) - gross) - fees,
        )
        if b.m >= start:
            if filled == closed:
                break
            continue
        if adding:
            if sign * (b.close - avg) <= -0.01 * avg:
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
    return {
        "net": sign * (received - gross) - fees if filled == closed else np.nan,
        "qty": filled,
        "desired": desired,
        "entry": gross / max(1, filled),
        "fee": fees,
        "slip": slip,
        "start": start,
        "left": filled - closed,
        "budget": budget,
        "room": adverse - 0.26 * max(budget, gross),
    }


def simulate(model, bp=10, rate=0.025, delay=0, seed=500000):
    cash = peak = size = opening = seed
    bank = 0
    rows = []
    adaptive = model.startswith("adaptive")
    ceiling = int(model.split("_")[1]) * 100000 if model.split("_")[-1].isdigit() else np.inf
    freq = {"daily": "D", "annual": "Y", "quarterly": "Q"}.get(model, "M")
    periods = t.date.dt.to_period(freq)
    ends = periods.ne(periods.shift(-1))
    if freq != "D":
        ends.iloc[-1] = False
    for i, r in enumerate(t.itertuples()):
        wealth = cash + bank
        dd = 1 - wealth / peak
        risk = 0.04
        if adaptive:
            risk = 0.035 if dd < 0.05 else 0.025 if dd < 0.10 else 0.015
            if dd >= 0.15 and model != "adaptive_floor":
                risk = 0
        z = fill(r, size, risk, bp, rate, delay)
        if z["left"] or cash + z["room"] < 0:
            return pd.DataFrame(
                rows
            ), f"{r.date.date()} {r.symbol} residual={z['left']} room={cash + z['room']:.0f}"
        cash += z["net"]
        peak = max(peak, cash + bank)
        if ends[i] and model != "fixed":
            loss = 1 - (cash + bank) / peak
            retain = (
                (1 if loss < 0.05 else 0.5 if loss < 0.10 else 0)
                if adaptive
                else (0.5 if model == "half" else 1)
            )
            payout = max(0, cash - opening) * (1 - retain)
            payout = max(payout, cash - ceiling)
            bank += payout
            cash -= payout
            opening = cash
        rows.append(
            dict(
                date=r.date,
                symbol=r.symbol,
                model=model,
                size=size,
                risk=risk,
                cash=cash,
                bank=bank,
                wealth=cash + bank,
                dd=100 * (1 - (cash + bank) / peak),
                **z,
            )
        )
        if ends[i] and model != "fixed":
            size = cash
    return pd.DataFrame(rows), "ok"


def summary(q, seed):
    x = q.wealth.to_numpy()
    peak = np.maximum.accumulate(np.maximum(seed, x))
    return {
        "end": x[-1],
        "cash": q.cash.iloc[-1],
        "withdrawn": q.bank.iloc[-1],
        "net": q.net.sum(),
        "roi": 100 * (x[-1] / seed - 1),
        "dd": 100 * (1 - x / peak).max(),
        "dd_inr": (peak - x).max(),
        "fees": q.fee.sum(),
        "slip": q.slip.sum(),
        "trades": (q.qty > 0).sum(),
        "partial": ((q.qty > 0) & (q.qty < q.desired)).sum(),
        "paused": (q.risk == 0).sum(),
        "fill_pct": 100 * q.qty.sum() / max(1, q.desired.sum()),
    }


models = [
    "fixed",
    "annual",
    "quarterly",
    "monthly",
    "daily",
    "half",
    "adaptive",
    "adaptive_floor",
] + [f"{m}_{n}" for m in ["adaptive", "monthly"] for n in [6, 8, 10, 12, 15, 20, 25, 30]]
results = []
annual = []
logs = []
for case, bp, rate, delay in [
    ("base", 10, 0.025, 0),
    ("bp15", 15, 0.025, 0),
    ("bp20", 20, 0.025, 0),
    ("rate1", 10, 0.01, 0),
    ("rate2", 10, 0.02, 0),
    ("delay", 10, 0.025, 1),
    ("combined", 20, 0.015, 1),
]:
    for model in models:
        a, status = simulate(model, bp, rate, delay)
        row = {"model": model, "case": case, "status": status}
        if status == "ok":
            row.update(summary(a, 500000))
            row["pause_date"] = a.loc[a.risk == 0, "date"].min()
            if case == "base":
                if model == "fixed":
                    for col in ["qty", "entry", "net", "fee", "start", "left"]:
                        np.testing.assert_allclose(a[col], ref[col], atol=0.001, rtol=0)
                logs.append(a)
                opening = 500000
                for y, q in a.groupby(a.date.dt.year):
                    annual.append(dict(model=model, year=y, opening=opening, **summary(q, opening)))
                    opening = q.wealth.iloc[-1]
        results.append(row)
    print(
        case,
        [
            (r["model"], r["status"] if r["status"] != "ok" else round(r["end"]))
            for r in results[-len(models) :]
        ],
    )
pd.DataFrame(results).to_csv(out / "results.csv", index=False)
pd.DataFrame(annual).to_csv(out / "annual.csv", index=False)
pd.concat(logs).to_csv(out / "ledger.csv", index=False)
