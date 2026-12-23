import hashlib
import sys
from pathlib import Path

import numpy as np
import pandas as pd

out, source, dest = map(Path, sys.argv[1:4])
dest.mkdir(exist_ok=True)
if (
    hashlib.sha256((out / "risk4.csv").read_bytes()).hexdigest()
    != "ee2b25de7bc9319d0f0cfd4dba3662513be0494625286724e9be37714ac31e0f"  # pragma: allowlist secret  (ledger SHA256)
):
    raise ValueError("lock")
sys.path.insert(0, str(source.resolve()))
import study as st

f = pd.read_csv(out / "risk4.csv", parse_dates=["date"])
yr = f.date.dt.year.to_numpy()

from study import base, c, charge, h, ids, k, lows, px, side, slow, v


def run(
    bps=10,
    rate=0.025,
    risk=4,
    stop_pct=0.015,
    trail=0.03,
    target=0.08,
    long_target=0.06,
    threshold=0.003,
    limit=0.01,
    delay=0,
    end=315,
    fee_mult=1,
    lag=1,
    blackout=False,
):
    sl = np.where(slow, trail, stop_pct)
    tp = np.where(side < 0, target, long_target)
    configs = [(1250000, risk, "stable", limit)]
    a = pd.DataFrame(configs, columns=["cap", "risk", "filter", "guard"])
    level = np.minimum(base, np.where(side < 0, a.cap.to_numpy()[:, None], 1250000))
    level = np.minimum(level, 5000 * a.risk.to_numpy()[:, None] / sl)
    weak = (base > 1e6) & (side < 0)
    for name, condition in [
        ("stable", c[:, 5] > c[:, 4] * (1 + threshold)),
        ("follow", c[:, 5] >= c[:, 4]),
        ("mid", c[:, 5] >= (h[:, 5] + lows[:, 5]) / 2),
    ]:
        level[(a["filter"].to_numpy()[:, None] == name) & weak & condition] = 0
    want = np.floor(level / c[ids, k - 1])
    guard = a.guard.to_numpy()[:, None]
    start = np.full(want.shape, end)
    paid, qty, cost, net, left, peak = [np.zeros_like(want) for _ in range(6)]
    worst = np.full(want.shape, np.inf)
    cap = np.where(h > lows, np.floor(v * rate), 0)
    for m in range(6, 360):
        if blackout and 315 <= m < 320:
            continue
        enter = (m > k + delay) & (m <= k + delay + 5) & (m < start)
        sell = m >= start
        q = np.minimum(cap[:, m], np.where(enter, want - qty, np.where(sell, left, 0)))
        direction = np.where(enter, side, -side)
        value = q * px[:, m] * (1 + direction * bps / 10000)
        cost += fee_mult * charge(value, direction < 0)
        paid += value * enter
        net -= value * direction
        worst = np.where(
            (left > 0) | enter, np.fmin(worst, np.where(side > 0, lows[:, m], -h[:, m])), worst
        )
        qty += q * enter
        left += np.where(enter, q, -q)
        avg = paid / np.maximum(qty, 1)
        stop = np.where(slow, np.maximum(peak, avg), avg) * (1 - side * sl)
        monitor = (m > k + delay + 5) & (m < start)
        touch = np.where(
            side < 0,
            (h[:, m] >= stop) | (lows[:, m] <= avg * (1 - tp)),
            (lows[:, m] <= stop) | (~slow & (h[:, m] >= avg * (1 + tp))),
        )
        # Only completed close, including purchased slices of this minute.
        early = enter & (guard > 0) & (side * (c[:, m] - avg) <= -guard * avg)
        start[(qty > 0) & (early | (monitor & touch))] = min(end, m + lag)
        peak = np.where(monitor, np.fmax(peak, h[:, m]), peak)
        if m >= end and not left.any():
            break
    pnl = net - cost + side * left * avg * (1 - side * 0.10)
    adverse = (np.where(qty > 0, worst, 0) - side * avg) * qty - cost
    z = np.stack([pnl, adverse - 0.26 * level, left, qty, avg, cost, start, level], axis=2)

    return z[0]


def stats(name, z):
    for year in range(2021, 2027):
        w = z[yr == year]
        x = w[:, 0]
        cash = 500000 + x.cumsum()
        dd = (1 - cash / np.maximum.accumulate(np.maximum(cash, 500000))).max() * 100
        mon = np.bincount(f.date.dt.month[yr == year], weights=x)
        rows.append(
            {
                "name": name,
                "year": year,
                "trades": (w[:, 3] > 0).sum(),
                "roi": x.sum() / 5000,
                "dd": dd,
                "fees": w[:, 5].sum(),
                "left": w[:, 2].sum(),
                "room": (cash - x + w[:, 1]).min(),
                "green": (mon > 0).sum(),
                "pf": x[x > 0].sum() / -x[x < 0].sum(),
                "worst": x.min(),
            }
        )


rows = []
z = run()
np.testing.assert_allclose(z, f[st.fields], atol=0.001, rtol=0)
stats("base", z)
for key, vals in {
    "bps": [5, 12, 15, 20, 25, 30, 50],
    "rate": [0.005, 0.01, 0.015, 0.02, 0.05],
    "risk": [2, 3, 3.5, 4.5, 5],
    "stop_pct": [0.01, 0.0125, 0.0175, 0.02, 0.025],
    "trail": [0.02, 0.025, 0.035, 0.04],
    "target": [0.05, 0.06, 0.07, 0.09, 0.10, 0.12],
    "long_target": [0.04, 0.05, 0.07, 0.08],
    "threshold": [0, 0.001, 0.002, 0.004, 0.005, 0.006],
    "limit": [0, 0.005, 0.0075, 0.0125, 0.015, 0.02],
    "delay": [1, 2, 3, 5],
    "end": [285, 300, 330, 345, 355],
    "fee_mult": [1.25, 1.5, 2],
    "lag": [2, 4],
    "blackout": [True],
}.items():
    for val in vals:
        stats(f"{key}_{val}", run(**{key: val}))
stats("friction", run(bps=20, rate=0.015, delay=1, lag=2, fee_mult=1.25))
for key in ["best1", "best5", "best10", "month", "quarter", "stocks10", "long", "short"]:
    u = z.copy()
    for _, q in f.groupby(yr):
        if key.startswith("best"):
            ix = q.nlargest(int(key[4:]), "net").index
        elif key in ["long", "short"]:
            ix = q[q.side != key].index
        else:
            col = q.symbol if key == "stocks10" else getattr(q.date.dt, key)
            ix = q[
                col.isin(q.groupby(col).net.sum().nlargest(10 if key == "stocks10" else 1).index)
            ].index
        u[ix] = 0
    stats(key, u)
r = pd.DataFrame(rows)
r.to_csv(dest / "annual.csv", index=False)
a = r.groupby("name", sort=False).agg(
    min_roi=("roi", "min"),
    max_dd=("dd", "max"),
    green=("green", "sum"),
    left=("left", "sum"),
    room=("room", "min"),
    min_pf=("pf", "min"),
)
a.to_csv(dest / "sensitivity.csv")
print(a.round(2).to_string())
print(r.iloc[:6].round(2).to_string(index=False))
