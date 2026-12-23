"""Independent vectorized minute replay and cash conservation checks."""

import sys
from pathlib import Path

import numpy as np
import pandas as pd

old, new, out = map(Path, sys.argv[1:])
t = pd.concat(
    [pd.read_csv(p / "original.csv", parse_dates=["date"]) for p in (old, new)], ignore_index=True
)
bars = pd.concat(pd.read_parquet(p) for d in (old, new) for p in sorted(d.glob("bars*.parquet")))


def panel(col):
    return (
        bars.pivot(index="date", columns="m", values=col)
        .reindex(index=t.date, columns=range(360))
        .to_numpy(float)
    )


o, h, lows, c, v = map(panel, ["open", "high", "low", "close", "volume"])
px = np.nan_to_num((o + h + lows + c) / 4)
side = np.where(t.side.eq("short"), -1, 1)
k = t.stage.fillna(5).to_numpy(int)
slow = k == 15
sl = np.where(slow, 0.03, 0.015)
tp = np.where(side < 0, 0.08, 0.06)
base = t.level.to_numpy() * 250000
ids = np.arange(len(t))


def charge(value, sell):
    return (np.minimum(20, 0.0003 * value) + 0.000031701 * value) * 1.18 + value * np.where(
        sell, 0.00025, 0.00003
    )


def execute(level):
    bps = 10
    rate = 0.025
    guard = 0.01
    want = np.floor(level / c[ids, k - 1])

    start = np.full(want.shape, 315)
    paid, qty, cost, net, left, peak = [np.zeros_like(want) for _ in range(6)]
    worst = np.full(want.shape, np.inf)
    cap = np.where(h > lows, np.floor(v * rate), 0)
    for m in range(6, 360):
        enter = (m > k) & (m <= k + 5) & (m < start)
        sell = m >= start
        q = np.minimum(cap[:, m], np.where(enter, want - qty, np.where(sell, left, 0)))
        direction = np.where(enter, side, -side)
        value = q * px[:, m] * (1 + direction * bps / 10000)
        cost += charge(value, direction < 0)
        paid += value * enter
        net -= value * direction
        worst = np.where(
            (left > 0) | enter, np.fmin(worst, np.where(side > 0, lows[:, m], -h[:, m])), worst
        )
        qty += q * enter
        left += np.where(enter, q, -q)
        avg = paid / np.maximum(qty, 1)
        stop = np.where(slow, np.maximum(peak, avg), avg) * (1 - side * sl)
        monitor = (m > k + 5) & (m < start)
        touch = np.where(
            side < 0,
            (h[:, m] >= stop) | (lows[:, m] <= avg * (1 - tp)),
            (lows[:, m] <= stop) | (~slow & (h[:, m] >= avg * (1 + tp))),
        )
        # Only completed close, including purchased slices of this minute.
        early = enter & (guard > 0) & (side * (c[:, m] - avg) <= -guard * avg)
        start[(qty > 0) & (early | (monitor & touch))] = m + 1
        peak = np.where(monitor, np.fmax(peak, h[:, m]), peak)
        if m >= 315 and not left.any():
            break
    pnl = net - cost + side * left * avg * (1 - side * 0.10)
    adverse = (np.where(qty > 0, worst, 0) - side * avg) * qty - cost
    z = np.stack([pnl, adverse - 0.26 * level, left, qty, avg, cost, start, level], axis=2)

    return z


ledger = pd.read_csv(out / "ledger.csv", parse_dates=["date"])
rows = []
monthly = []
for label, a in ledger.groupby("model"):
    budget = np.minimum(base / 500000, a.risk.to_numpy() / sl) * a["size"].to_numpy()
    budget[(base > 1e6) & (side < 0) & (c[:, 5] > c[:, 4] * 1.003)] = 0
    z = execute(budget[None, :])[0]
    np.testing.assert_allclose(
        z[:, [0, 2, 3, 4, 5, 6, 7]],
        a[["net", "left", "qty", "entry", "fee", "start", "budget"]],
        atol=0.001,
        rtol=0,
    )
    np.testing.assert_allclose(500000 + a.net.cumsum(), a.cash + a.bank, atol=0.001, rtol=0)
    if (a.bank.diff() < -0.001).any():
        raise ValueError("withdrawals")
    nav = (1 + a.net / a.cash.shift(fill_value=500000)).cumprod()
    a = a.assign(nav=nav, active_dd=100 * (1 - nav / nav.cummax().clip(lower=1)))
    rows.append(
        {
            "model": label,
            "active_dd": a.active_dd.max(),
            "wealth_dd": a.dd.max(),
            "cagr": 100
            * (
                (a.wealth.iloc[-1] / 500000)
                ** (365.25 / ((a.date.iloc[-1] - pd.Timestamp("2021-01-01")).days + 1))
                - 1
            ),
        }
    )
    for period, b in a.groupby(a.date.dt.to_period("M")):
        monthly.append(
            {
                "model": label,
                "month": period,
                "net": b.net.sum(),
                "cash": b.cash.iloc[-1],
                "bank": b.bank.iloc[-1],
                "wealth": b.wealth.iloc[-1],
                "dd": b.dd.max(),
                "active_dd": b.active_dd.max(),
            }
        )
pd.DataFrame(rows).to_csv(out / "risk.csv", index=False)
pd.DataFrame(monthly).to_csv(out / "monthly.csv", index=False)
print("verified", len(ledger))
# Track each capped adaptive account from inception. Select at prior close.
# These are shadow account test years, not a stitched portfolio.
walk = []
for year in range(2022, 2027):
    choices = []
    for cap in [6, 8, 10, 12, 15, 20, 25, 30]:
        name = f"adaptive_{cap}"
        path = ledger[ledger.model == name]
        past = path[path.date.dt.year < year]
        if past.empty:
            raise ValueError("missing capped history")
        if past.dd.max() < 15:
            choices.append((past.wealth.iloc[-1], -cap))
    if not choices:
        raise ValueError("no eligible cap")
    initial, neg = max(choices)
    a = ledger[(ledger.model == f"adaptive_{-neg}") & (ledger.date.dt.year == year)]
    x = a.wealth.to_numpy()
    walk.append(
        {
            "year": year,
            "cap": -neg,
            "opening": initial,
            "roi": 100 * (x[-1] / initial - 1),
            "dd": 100 * (1 - x / np.maximum.accumulate(np.maximum(x, initial))).max(),
            "paused": (a.risk == 0).sum(),
        }
    )
walk = pd.DataFrame(walk)
walk.to_csv(out / "walk.csv", index=False)
print(walk.round(2))
