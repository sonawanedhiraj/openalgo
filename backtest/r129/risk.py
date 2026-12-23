"""R129. Inputs are frozen picks and raw minute panels from R127 and R128."""

import sys
from pathlib import Path

import numpy as np
import pandas as pd

src, raw, out = map(Path, sys.argv[1:4])
out.mkdir(exist_ok=True, parents=True)


def costs(value, sell):
    return (np.minimum(20, 0.0003 * value) + 0.000031701 * value) * 1.18 + value * (
        0.00025 if sell else 0.00003
    )


def bank(t, prefix, bp, rate):
    b = pd.read_parquet(raw / (prefix + "raw.parquet"))

    def panel(col):
        return (
            b.pivot(index="dt", columns="m", values=col)
            .reindex(index=t.dt, columns=range(360))
            .to_numpy(float)
        )

    o, h, lo, c, v = map(panel, ["open", "high", "low", "close", "volume"])
    if not (
        np.allclose(o[:, 0], t.op)
        and np.allclose(c[:, 4], t.signal)
        and np.allclose((c[:, :5] * v[:, :5]).sum(1), t.v5)
    ):
        raise ValueError("source mismatch")
    cap = np.where((h > lo) & (v > 0), np.floor(v * rate), 0)
    px = np.nan_to_num((o + h + lo + c) / 4)
    records = []
    for level in range(6):
        want = np.floor(np.minimum(level * 250000, t.v5.to_numpy() * 0.01) / t.signal.to_numpy())
        fills = np.diff(np.minimum(cap[:, 6:11].cumsum(1), want[:, None]), axis=1, prepend=0)
        qty = fills.sum(1)
        sale = fills * px[:, 6:11] * (1 - bp / 10000)
        fee = costs(sale, True).sum(1)
        entry = sale.sum(1) / np.maximum(1, qty)
        hit = (h[:, 11:315] >= entry[:, None] * 1.015) | (lo[:, 11:315] <= entry[:, None] * 0.92)
        start = np.minimum(315, np.where(hit.any(1), hit.argmax(1) + 12, 315))
        left = qty.copy()
        paid = np.zeros(len(t))
        worst = np.nanmax(h[:, 6:12], axis=1)
        for m in range(12, 360):
            worst = np.where(left > 0, np.fmax(worst, h[:, m]), worst)
            f = np.where(start <= m, np.minimum(left, cap[:, m]), 0)
            val = f * px[:, m] * (1 + bp / 10000)
            paid += val
            fee += costs(val, False)
            left -= f
        net = sale.sum(1) - paid - fee
        records.append([net, (entry - worst) * qty - fee, left, qty, fee, start, entry, want])
    return np.array(records)


def study(prefix, bp, rate):
    t = pd.read_csv(src / (prefix + "gap0.015_red0.009_v5.csv"), parse_dates=["dt"])
    data = bank(t, prefix, bp, rate)
    policies = {"base": np.full(len(t), 5)}
    for feature, x, levels in [
        ("range", (t.h5 / t.l5 - 1) * 100, [1.5, 2, 2.5, 3, 4]),
        ("drop", (1 - t.signal / t.op) * 100, [1.2, 1.5, 2, 2.5]),
        ("gap", (t.op / t.prev - 1) * 100, [2, 2.5, 3, 4]),
        ("turnover", t.v5 / 1e7, [30, 50, 75, 100]),
        ("prior", t.liq / 1e7, [200, 300, 500]),
        ("trend", t.trend * 100, [-5, 0, 5, 10]),
        ("change", (t.signal / t.prev - 1) * 100, [0, 0.5, 1, 2]),
        ("bounce", (t.signal / t.l5 - 1) * 100, [0.1, 0.25, 0.5]),
    ]:
        for k in levels:
            for sign in ["above", "below"]:
                mask = x > k if sign == "above" else x < k
                for size in [0, 2, 3, 4]:
                    policies[f"{feature}_{sign}_{k}_{size}"] = np.where(mask, size, 5)
    for months in [False, True]:
        for threshold in [3, 5, 7.5, 10, 15, 20]:
            for size in [1, 2, 3, 4]:
                levels = []
                peak = total = 0
                old = None
                for i, d in enumerate(t.dt):
                    period = d.month if months else d.year
                    if period != old:
                        peak = total = 0
                    old = period
                    level = size if peak - total >= threshold * 5000 else 5
                    levels.append(level)
                    total += data[level, 0, i]
                    peak = max(peak, total)
                policies[f"dd_{months}_{threshold}_{size}"] = levels
    # Exploratory two-factor rule: scale down weak openings or thin turnover.
    for metric, x, levels in [
        ("span", 100 * (t.h5 / t.l5 - 1), [1.5, 2, 2.5, 3]),
        ("fall", 100 * (1 - t.signal / t.op), [1.25, 1.5, 1.75, 2]),
    ]:
        for k in levels:
            for floor in [30, 50, 75, 100]:
                for weak in [0, 1, 2, 3, 4]:
                    for thin in [0, 1, 2, 3]:
                        policies[f"{metric}_{k}_{weak}_thin_{floor}_{thin}"] = np.minimum(
                            np.where(x < k, weak, 5), np.where(t.v5 < floor * 1e7, thin, 5)
                        )
    choices = np.array(list(policies.values()))
    idx = np.arange(len(t))
    pnl = data[choices, 0, idx]
    stats = pd.DataFrame(
        {
            "rule": list(policies),
            "trades": (choices > 0).sum(1),
            "residual": data[choices, 2, idx].sum(1),
        }
    )
    monthly = []
    annual = []
    for year in range(2021, 2027):
        mask = t.dt.dt.year.eq(year).to_numpy()
        net = pnl[:, mask]
        eq = 500000 + net.cumsum(1)
        peak = np.maximum.accumulate(np.maximum(eq, 500000), axis=1)
        dd = (1 - eq / peak).max(1) * 100
        room = (eq - net + data[choices, 1, idx][:, mask] - choices[:, mask] * 65000).min(1)
        stats[str(year)] = net.sum(1) / 5000
        annual.append((dd, room))
        for m in range(1, 13):
            monthly.append(pnl[:, mask & t.dt.dt.month.eq(m).to_numpy()].sum(1))
    month = np.array(monthly).T
    for n, label in [(3, "train"), (5, "full"), (6, "all")]:
        stats[label + "_min"] = stats[[str(y) for y in range(2021, 2021 + n)]].min(axis=1)
        stats[label + "_dd"] = np.max([a[0] for a in annual[:n]], axis=0)
        stats[label + "_green"] = (month[:, : 12 * n] > 0).sum(1)
        stats[label + "_worst"] = month[:, : 12 * n].min(1) / 5000
        stats[label + "_room"] = np.min([a[1] for a in annual[:n]], axis=0)
    stats["score"] = stats.train_green * 2 - stats.train_dd + stats.train_worst
    tag = f"{prefix}risk_{bp}_{rate}"
    stats.to_csv(out / (tag + ".csv"), index=False)
    if bp == 10 and rate == 0.025 and not prefix:
        old = pd.read_csv(raw / "ledger_500000_2.5_10_0.025_1.5_8_315.csv")
        if not np.allclose(old.pnl, pnl[0], rtol=0, atol=0.01):
            raise ValueError("baseline mismatch")
        print(stats[stats.train_min > 30].nlargest(3, "score").to_string(index=False))
        print(
            stats[(stats.all_min > 30) & (stats.all_room >= 0) & (stats.residual == 0)]
            .sort_values(["all_green", "all_dd"], ascending=[False, True])
            .head(6)
            .to_string(index=False)
        )
    for rule in ["span_2.5_2_thin_50_1", "base", "range_below_2.5_2", "drop_below_1.5_2"]:
        j = list(policies).index(rule)
        led = t[["dt", "symbol"]].copy()
        led["level"] = choices[j]
        for field, name in enumerate(
            ["net", "adverse", "residual", "qty", "fees", "cover_min", "entry", "wanted"]
        ):
            led[name] = data[choices[j], field, idx]
        if rule == "span_2.5_2_thin_50_1":
            led.to_csv(out / (tag + "_selected.csv"), index=False)
        if not prefix and bp == 10 and rate == 0.025:
            led.to_csv(out / (rule + ".csv"), index=False)
            led.groupby(led.dt.dt.to_period("M")).net.sum().to_csv(out / (rule + "_monthly.csv"))
    return t, choices, stats, data, month


for universe in ["", "fo_"]:
    for slip, part in [(10, 0.025), (10, 0.05), (15, 0.025), (15, 0.05), (12, 0.025), (10, 0.02)]:
        study(universe, slip, part)
