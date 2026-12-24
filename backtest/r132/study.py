"""R132 dynamic tier and shared-capital intraday simulation."""

import sys
from itertools import product
from pathlib import Path

import numpy as np
import pandas as pd

out, shorts = map(Path, sys.argv[1:3])
u = pd.read_parquet(out / "keys.parquet").set_index("id")
p = pd.read_parquet(out / "rules.parquet")
bars = pd.concat(pd.read_parquet(f) for f in out.glob("bars*.parquet"))
loc = u.index.get_indexer(bars.id), bars.m.to_numpy(int)


def panel(name):
    x = np.full((len(u), 360), np.nan)
    x[loc] = bars[name]
    return x


o, h, lo, c, v = map(panel, ["open", "high", "low", "close", "volume"])
bars = None
if not np.allclose(c[:, 4], u.c5):
    raise ValueError("signals")
price = np.nan_to_num((o + h + lo + c) / 4)
del o
# Completed minute closes weighted by traded shares approximate VWAP.
vw = np.cumsum((v * c)[:, :15], 1) / np.maximum(1, np.cumsum(v[:, :15], 1))
late = []
for name, mask in [
    ("reclaim", (c[:, 4] < vw[:, 4]) & (c[:, 14] > vw[:, 14]) & (u.change < 0)),
    ("orb", (c[:, 14] > u.h5) & (u.rv > 2)),
    ("recover", (c[:, 14] > c[:, 4] * 1.01) & (u.gap < -0.01)),
]:
    for sort in ["rv", "v5"]:
        q = (
            u[mask & np.isfinite(vw[:, 14])]
            .sort_values(["dt", sort, "symbol"], ascending=[True, False, True])
            .groupby("dt")
            .head(2)
        )
        late.extend((name + "_" + sort, i, r) for i, r in q.groupby("dt").cumcount().items())
late = pd.DataFrame(late, columns=p.columns)
dates = pd.DatetimeIndex(
    sorted(
        set(u.dt) | set(pd.read_csv(shorts / "risk_10_0.025_selected.csv", parse_dates=["dt"]).dt)
    )
)


def account(bp, rate):
    return (
        pd.read_csv(shorts / f"risk_{bp}_{rate}_selected.csv", parse_dates=["dt"])
        .set_index("dt")
        .reindex(dates)
        .fillna(0)
    )


def fees(value, sell):
    return (np.minimum(20, 0.0003 * value) + 0.000031701 * value) * 1.18 + value * (
        0.00025 if sell else 0.00003
    )


settings = [
    (0.75, 2, 75),
    (1, 3, 135),
    (1.5, 4, 195),
    (1.5, 6, 315),
    (2, 4, 315),
    (2.5, 8, 315),
    (3, 10, 315),
    (2, 6, 195),
    (1, 2, 315),
    (2, 0, 315),
    (1.5, 0, 195),
    (3, 0, 315),
]


def bank(keys, k, bp, rate, params, levels):
    H, L, P, V = h[keys], lo[keys], price[keys], v[keys]
    cap = np.where(H > L, np.floor(V * rate), 0)
    signal = c[keys, k - 1]
    records = {cfg: np.zeros((6, len(keys) + 1, 7)) for cfg in params}
    worst = np.minimum.accumulate(np.where(np.isfinite(L), L, np.inf)[:, k + 1 :], axis=1)
    trailing = np.fmax.accumulate(H[:, k + 6 : 315], axis=1)
    for size in levels:
        want = np.floor(250000 * size / signal)
        parts = np.diff(
            np.minimum(cap[:, k + 1 : k + 6].cumsum(1), want[:, None]), axis=1, prepend=0
        )
        qty = parts.sum(1)
        buy = parts * P[:, k + 1 : k + 6] * (1 + bp / 10000)
        paid = buy.sum(1)
        entry = paid / np.maximum(1, qty)
        fee = fees(buy, False).sum(1)
        for sl, tp, end in params:
            base = entry[:, None]
            high = H[:, k + 6 : end]
            stop = (
                base
                if tp
                else np.maximum(base, np.column_stack([entry, trailing[:, : high.shape[1] - 1]]))
            )
            hit = L[:, k + 6 : end] <= stop * (1 - sl / 100)
            if tp:
                hit |= high >= base * (1 + tp / 100)
            start = np.minimum(end, np.where(hit.any(1), hit.argmax(1) + k + 7, end))
            left = qty.copy()
            cost = fee.copy()
            proceeds = np.zeros(len(keys))
            last = start.copy()
            for j in range(360):
                ix = np.flatnonzero((left > 0) & (start + j < 360))
                if not len(ix):
                    break
                m = start[ix] + j
                last[ix] = m
                amount = np.minimum(left[ix], cap[ix, m])
                value = amount * P[ix, m] * (1 - bp / 10000)
                proceeds[ix] += value
                cost[ix] += fees(value, True)
                left[ix] -= amount
            adverse = (
                np.where(qty > 0, worst[np.arange(len(keys)), last - k - 1], 0) - entry
            ) * qty - cost
            records[sl, tp, end][size, 1:] = np.column_stack(
                [proceeds - paid - cost, adverse, left, qty, entry, cost, start]
            )
    return records


def tiers(x):
    span = x.span.to_numpy()
    return {
        "turnover": np.select([x.v5 >= 1e9, x.v5 >= 5e8], [5, 3], 1),
        "risk": np.select([span < 0.015, span < 0.025, span < 0.035, span < 0.05], [5, 4, 3, 2], 1),
        "strength": np.select([span > 0.035, span > 0.025, span > 0.015], [5, 4, 2], 1),
        "selective": np.select([x.v5 < 5e8, span < 0.025], [1, 2], 5),
        "market": np.where(x.bull, np.where(x.rv >= 5, 5, 3), 1),
        "cautious": np.where((x.v5 > 5e8) & (span > 0.02), 2, 1),
    }


def allocate(q, s):
    keys = np.unique(u.index.get_indexer(q.id))
    x = u.iloc[keys]
    names = sorted(q.rule.unique())
    picks = np.zeros((len(names), 2, len(dates)), int)
    picks[pd.Index(names).get_indexer(q.rule), q["rank"], dates.get_indexer(u.loc[q.id, "dt"])] = (
        x.index.get_indexer(q.id) + 1
    )
    syms = np.r_[[None], x.symbol.to_numpy()]
    for name, tier in tiers(x).items():
        desired = np.r_[0, tier][picks]
        for slots in [1, 2]:
            for route in ["idle", "shared"]:
                meta = pd.DataFrame({"rule": names, "tier": name, "slots": slots, "route": route})
                positions = []
                for combo in [False, True]:
                    available = 5 - s.level.to_numpy(int) * combo
                    if combo and route == "idle":
                        available *= s.level.to_numpy() == 0
                    orders = []
                    for j in range(slots):
                        level = np.minimum(desired[:, j], available)
                        if combo:
                            level = np.where(syms[picks[:, j]] == s.symbol.to_numpy(), 0, level)
                        if j == 0 and slots == 2:
                            level = np.minimum(level, 3)
                        orders.append((level, picks[:, j]))
                        available = available - level
                    positions.append(orders)
                yield keys, meta, positions


def evaluate(orders, record, combo, s):
    n = orders[0][0].shape[0]
    net = np.zeros((n, len(dates)))
    risk = net.copy()
    left = net.copy()
    count = net.copy()
    for level, ix in orders:
        t = record[level, ix]
        net += t[:, :, 0]
        risk += t[:, :, 1] - 65000 * level
        left += t[:, :, 2]
        count += t[:, :, 3] > 0
    if combo:
        net += s.net.to_numpy()
        risk += s.adverse.to_numpy() - 65000 * s.level.to_numpy()
        left += s.residual.to_numpy()
        count += s.qty.to_numpy() > 0
    return net, risk, left, count


def summarize(arr, prefix):
    net, risk, left, count = arr
    stats = {}
    green = np.add.reduceat(net, np.flatnonzero(~dates.to_period("M").duplicated()), axis=1)
    if green.shape[1] != 72:
        raise ValueError("month count")
    for year in range(2021, 2027):
        mask = dates.year == year
        val = net[:, mask]
        eq = 500000 + val.cumsum(1)
        stats[f"r{year}"] = val.sum(1) / 5000
        stats[f"d{year}"] = 100 * (
            1 - eq / np.maximum.accumulate(np.maximum(500000, eq), axis=1)
        ).max(1)
        stats[f"n{year}"] = count[:, mask].sum(1)
        stats[f"ok{year}"] = (left[:, mask].sum(1) == 0) & ((eq - val + risk[:, mask]).min(1) >= 0)
    for label, n in [("fit", 3), ("full", 5), ("all", 6)]:
        for field, agg in [("r", np.min), ("d", np.max), ("ok", np.all), ("n", np.min)]:
            stats[label + field] = agg(
                [stats[f"{field}{i}"] for i in range(2021, 2021 + n)], axis=0
            )
        stats[label + "g"] = (green[:, : 12 * n] > 0).mean(1) * 100
    return pd.DataFrame(stats).add_prefix(prefix)


def screen():
    s = account(10, 0.025)
    rows = []
    for k, q in [(5, p), (15, late)]:
        runs = list(allocate(q, s))
        data = bank(runs[0][0], k, 10, 0.025, settings, range(1, 6))
        print("bank", k, flush=True)
        for cfg, record in data.items():
            for _, meta, positions in runs:
                tables = [meta.assign(k=k, sl=cfg[0], tp=cfg[1], end=cfg[2])]
                for j, orders in enumerate(positions):
                    tables.append(summarize(evaluate(orders, record, j, s), "C" if j else "L"))
                rows.append(pd.concat(tables, axis=1))
    a = pd.concat(rows, ignore_index=True)
    for label in ["fit", "full"]:
        a[label] = np.minimum.reduce(
            [
                a["L" + label + "r"] - 30,
                a["C" + label + "r"] - 50,
                20 - a["L" + label + "d"],
                20 - a["C" + label + "d"],
                a["L" + label + "g"] - 65,
                a["C" + label + "g"] - 65,
            ]
        )
    a = a.sort_values(["fit", "Cfitr"], ascending=False)
    a.to_csv(out / "grid.csv", index=False)
    valid = a[a.Lallok & a.Callok]
    print("full passes", sum(valid.full > 0))
    print(a[a.Lfitok & a.Cfitok & (a.Lfitn >= 15)].head(1).iloc[:, :8])


if __name__ == "__main__":
    screen()
