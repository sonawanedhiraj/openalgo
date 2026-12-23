"""R133 fixed-signal risk replay."""

import sys
from itertools import product
from pathlib import Path

import numpy as np
import pandas as pd

out = Path(sys.argv[1])
t = pd.read_csv(out / "original.csv", parse_dates=["date"])
bars = pd.concat(pd.read_parquet(f) for f in out.glob("bars*.parquet"))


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


def paths(budget, delay, bp, rate):
    ref = c[ids, k + delay - 1]
    want = np.floor(budget / np.where(np.isfinite(ref), ref, np.inf))
    cap = np.where((v > 0) & (h > lows), np.floor(v * rate), 0)
    gross = np.zeros(len(t))
    qty = gross.copy()
    cost = gross.copy()
    worst = gross.copy()
    start = np.full(len(t), 315)
    left = qty.copy()
    peak = qty.copy()
    for m in range(6, 360):
        enter = (m >= k + delay + 1) & (m <= k + delay + 5)
        monitor = (m >= k + delay + 6) & (m < start) & (qty > 0)
        entry = gross / np.maximum(qty, 1)
        stop = np.where(slow, np.maximum(entry, peak), entry) * (1 - side * sl)
        hit = np.where(
            side < 0,
            (h[:, m] >= stop) | (lows[:, m] <= entry * (1 - tp)),
            (lows[:, m] <= stop) | (~slow & (h[:, m] >= entry * (1 + tp))),
        )
        start[monitor & hit] = m + 1
        peak = np.where(monitor, np.fmax(peak, h[:, m]), peak)
        extreme = np.where(side > 0, lows[:, m], -h[:, m])
        worst = np.where(
            enter & (m == k + delay + 1),
            extreme,
            np.where(enter | (left > 0), np.fmin(worst, extreme), worst),
        )
        q = np.minimum(cap[:, m], np.where(enter, want - qty, np.where(m >= start, left, 0)))
        direction = np.where(enter, side, -side)
        value = q * px[:, m] * (1 + direction * bp / 10000)
        cost += charge(value, direction < 0)
        if m == 6:
            cash = np.zeros(len(t))
        cash -= direction * value
        gross += value * enter
        qty += q * enter
        left += np.where(enter, q, -q)
        if m >= 315 and not left.any():
            break
    # Exclude unresolved paths. Mark unclosed shares at a 10% adverse move for diagnostics.
    net = cash - cost + side * left * entry * (1 - side * 0.10)
    adverse = np.where(qty > 0, (worst - side * entry) * qty - cost, 0)
    return np.stack([net, adverse - 0.26 * budget, left, qty, entry, cost, start, budget], axis=1)


def configs():
    yield ("original", 0, 0, "all", 0, "none", 1)
    for cap, risk in (
        [(x, 0) for x in [250000, 500000, 750000, 875000, 1000000, 1125000, 1250000]]
        + [(0, x) for x in [1, 1.5, 2, 2.5, 3, 3.5, 3.75, 4, 5, 6]]
        + [(x, y) for x in [750000, 1000000] for y in [2, 2.5, 3, 4]]
    ):
        for scope in ["all", "short", "large_short", "large", "long"]:
            yield ("cap", cap, risk, scope, 0, "none", 1)
            for delay, confirm, frac in product(
                [1, 3, 5, 10], ["follow", "vwap", "break", "stable"], [0, 0.5]
            ):
                yield ("check", cap, risk, scope, delay, confirm, frac)


def policy(cfg):
    _, cap, risk, scope, delay, confirm, frac = cfg
    apply = {
        "all": base > 0,
        "short": side < 0,
        "large_short": (side < 0) & (base >= 1250000),
        "large": base >= 1250000,
        "long": side > 0,
    }[scope]
    target = np.minimum(base, cap or 1250000)
    if risk:
        target = np.minimum(target, 5000 * risk / sl)
    if delay:
        ref = c[ids, k + delay - 1]
        if confirm == "break":
            window = np.arange(360) < k[:, None]
            mark = np.where(
                side > 0,
                np.nanmax(np.where(window, h, np.nan), 1),
                np.nanmin(np.where(window, lows, np.nan), 1),
            )
        elif confirm == "vwap":
            window = np.arange(360) < (k + delay)[:, None]
            mark = np.nansum(np.where(window, c * v, 0), 1) / np.maximum(
                1, np.nansum(np.where(window, v, 0), 1)
            )
        else:
            mark = c[ids, k - 1] * (1 - (0.003 if confirm == "stable" else 0) * side)
        target = np.where(side * (ref - mark) > 0, target, target * frac)
        target = np.where(np.isfinite(ref), target, 0)
    return np.where(apply, target, base), np.where(apply, delay, 0)


fields = ["net", "room", "left", "qty", "entry", "fee", "start", "budget"]


def calculate(configs, bp, rate):
    from functools import lru_cache

    @lru_cache(None)
    def execute(size, delay):
        return paths(np.full(len(t), size), delay, bp, rate)

    data = []
    for cfg in configs:
        sizes, delays = policy(cfg)
        z = np.zeros((len(t), 8))
        for size in np.unique(sizes):
            if size == 0:
                continue
            for d in np.unique(delays[sizes == size]):
                mask = (sizes == size) & (delays == d)
                z[mask] = execute(size, int(d))[mask]
        data.append(z)
    return np.array(data)


def metrics(z):
    net = z[:, :, 0]
    r = {}
    mon = np.add.reduceat(net, np.flatnonzero(~t.date.dt.to_period("M").duplicated()), axis=1)
    for year in range(2021, 2027):
        mask = t.date.dt.year.eq(year).to_numpy()
        pnl = net[:, mask]
        bal = 500000 + pnl.cumsum(1)
        r[f"r{year}"] = pnl.sum(1) / 5000
        r[f"d{year}"] = 100 * (
            1 - bal / np.maximum.accumulate(np.maximum(500000, bal), axis=1)
        ).max(1)
        r[f"ok{year}"] = ((bal - pnl + z[:, mask, 1]).min(1) >= 0) & (z[:, mask, 2].sum(1) == 0)
    for label, n in [("train", 3), ("full", 5), ("all", 6)]:
        for key, agg in [("r", np.min), ("d", np.max), ("ok", np.all)]:
            r[label + key] = agg([r[f"{key}{y}"] for y in range(2021, 2021 + n)], axis=0)
        p = net[:, t.date.dt.year < 2021 + n]
        r[label + "loss"] = -np.minimum(p, 0).sum(1)
        r[label + "worst"] = -p.min(1)
        r[label + "green"] = (mon[:, : 12 * n] > 0).sum(1)
    r["trades"] = (z[:, :, 3] > 0).sum(1)
    r["net"] = net.sum(1)
    return pd.DataFrame(r)


names = ["mode", "cap", "risk", "scope", "delay", "confirm", "frac"]
if __name__ == "__main__":
    cfg = list(configs())
    z = calculate(cfg, 10, 0.025)
    if not np.allclose(t.net, z[0, :, 0], atol=0.01, rtol=0):
        raise ValueError("baseline mismatch")
    a = pd.concat([pd.DataFrame(cfg, columns=names), metrics(z)], axis=1)
    for key in ["train", "full", "all"]:
        a[key + "pass"] = (
            a[key + "ok"]
            & (a[key + "r"] >= 50)
            & (a[key + "d"] < 20)
            & (a[key + "worst"] < a[key + "worst"][0])
            & (a[key + "loss"] < a[key + "loss"][0])
        )
        print(key, a[key + "pass"].sum(), flush=True)
    a.to_csv(out / "grid.csv", index=False)
