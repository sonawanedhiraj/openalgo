"""Exploratory follow-up using only previous sessions for volume baselines."""

import sys
from collections import deque
from pathlib import Path

import numpy as np
import pandas as pd
from simulate import CUTOFF, panel, simulate, stream

CLOCK = {15: "0930", 30: "0945", 45: "1000", 75: "1030"}


def select(bars, reference, k):
    sample = bars[:, :k]
    o = sample[:, 0, 0]
    price = sample[:, -1, 3]
    turnover = (sample[:, :, 3] * sample[:, :, 4]).sum(axis=1)
    prior, high, low, typical = reference.T
    v = sample[:, :, 4].sum(axis=1)
    gap = o / prior - 1
    ok = (
        np.isfinite(sample).all(axis=(1, 2))
        & np.isfinite(reference).all(axis=1)
        & (typical > 0)
        & (price >= 100)
        & (turnover >= 1e8)
        & (np.abs(gap) <= 0.15)
    )
    n = int(ok.sum())
    if n < 50:
        return n, []
    ret = price / o - 1
    residual = ret - np.median(ret[ok])
    strength = np.abs(residual)
    side = np.sign(residual)
    rank = v / np.maximum(1, typical)
    heavy = rank >= 3
    outside = np.where(side > 0, price > high, price < low)
    total = price / prior - 1
    aligned = (np.sign(total) == side) & (np.sign(ret) == side)
    masks = {
        "early": ok,
        "volume": heavy,
        "range": heavy & outside,
        "gap": heavy & (gap * side >= 0.01),
        "against": heavy & (gap * side <= -0.01),
        "surprise": heavy,
        "event": heavy & (np.abs(total) >= 0.03) & aligned,
    }
    picks = []
    for label, mask in masks.items():
        candidates = np.flatnonzero(mask & ok & (strength >= 0.01))
        if len(candidates) > 0:
            score = rank if label == "surprise" else strength
            i = candidates[np.argmax(score[candidates])]
            picks.append((label, i, int(side[i])))
    return n, picks


def run(folder, dest):
    dest.mkdir(exist_ok=True, parents=True)
    past = deque(maxlen=20)
    previous = {}
    for year in [2024, 2025, 2026]:
        rows = []
        audit = []
        for date, frame in stream(folder / f"bars{year}.parquet"):
            symbols, bars, dup = panel(frame)
            today = {}
            if len(past) >= 10:
                sample = pd.concat(past, keys=range(len(past))).groupby(level=1)
                med = sample.median().where(sample.count() >= 10).reindex(symbols)
                prior = np.array(
                    [previous[x][:3] if x in previous else (np.nan,) * 3 for x in symbols]
                )
            for k, time in CLOCK.items():
                today[k] = bars[:, :k, 4].sum(axis=1)
                if len(past) < 10:
                    continue
                n, picks = select(bars, np.column_stack([prior, med[k].to_numpy()]), k)
                cache = {}
                missing = zero = 0
                for rule, i, s in picks:
                    path = bars[i]
                    if not np.isfinite(path[k : CUTOFF + 1]).all():
                        missing += 1
                        continue
                    if (i, s) not in cache:
                        cache[i, s] = simulate(path, k, s, previous[symbols[i]][3])
                    if not cache[i, s]:
                        zero += 1
                    for r in cache[i, s]:
                        rows.append(
                            {
                                "date": date,
                                "time": time,
                                "rule": rule,
                                "slot": "both",
                                "symbol": symbols[i],
                                **r,
                            }
                        )
                audit.append((date, time, dup, n, len(picks), missing, zero))
            past.append(pd.DataFrame(today, index=symbols))
            previous = {
                x: (z[-1, 3], z[:, 1].max(), z[:, 2].min(), z[-70:].copy())
                for x, z in zip(symbols, bars, strict=True)
                if np.isfinite(z).all()
            }
        pd.DataFrame(rows).to_csv(dest / f"trades{year}.csv", index=False)
        pd.DataFrame(
            audit,
            columns=[
                "date",
                "time",
                "duplicate_minutes",
                "eligible",
                "selected",
                "missing",
                "zero",
            ],
        ).to_csv(dest / f"audit{year}.csv", index=False)
        print(year, len(rows), flush=True)


if __name__ == "__main__":
    run(Path(sys.argv[1]), Path(sys.argv[2]))
