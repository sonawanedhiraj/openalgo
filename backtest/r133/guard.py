"""Protect partial fills during entry. Stop adding and liquidate next minute."""

from itertools import product

import numpy as np
import pandas as pd
from study import base, c, charge, h, ids, k, lows, metrics, out, px, side, sl, slow, t, tp, v


def run(bps, rate, subset=None):
    configs = list(
        product(
            [750000, 875000, 1000000, 1125000, 1250000],
            [2, 2.5, 3, 3.5, 4, 5, 7.5],
            ["none", "stable", "follow", "mid"],
            [0, 0.005, 0.01, 0.015],
        )
    )
    if subset is not None:
        configs = subset
    a = pd.DataFrame(configs, columns=["cap", "risk", "filter", "guard"])
    level = np.minimum(base, np.where(side < 0, a.cap.to_numpy()[:, None], 1250000))
    level = np.minimum(level, 5000 * a.risk.to_numpy()[:, None] / sl)
    weak = (base > 1e6) & (side < 0)
    for name, condition in [
        ("stable", c[:, 5] > c[:, 4] * 1.003),
        ("follow", c[:, 5] >= c[:, 4]),
        ("mid", c[:, 5] >= (h[:, 5] + lows[:, 5]) / 2),
    ]:
        level[(a["filter"].to_numpy()[:, None] == name) & weak & condition] = 0
    want = np.floor(level / c[ids, k - 1])
    guard = a.guard.to_numpy()[:, None]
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
    r = pd.concat([a, metrics(z)], axis=1).assign(bp=bps, rate=rate)
    return r, z


if __name__ == "__main__":
    r, z = run(10, 0.025)
    r.to_csv(out / "guard.csv", index=False)
    print(
        r[r.allok & (r.alld < 20) & (r.allr >= 50)]
        .nsmallest(5, "allworst")[
            ["cap", "risk", "filter", "guard", "allr", "alld", "allworst", "allloss", "net"]
        ]
        .to_string(index=False)
    )
