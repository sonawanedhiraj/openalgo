"""Run after verify. Approximate capital grid for block simulation."""

import numpy as np
import pandas as pd
from verify import base, c, execute, out, side, sl, t

rng = np.random.default_rng(136)
scale = np.arange(0, 2550000, 50000)
banks = []
for risk in [0.015, 0.025, 0.035, 0.04]:
    budget = scale[:, None] * np.minimum(base / 500000, risk / sl)
    budget[:, (base > 1000000) & (side < 0) & (c[:, 5] > c[:, 4] * 1.003)] = 0
    banks.append(execute(budget))
bank = np.array(banks)
n = 10000
paths = (rng.integers(len(t), size=(72, n, 1)) + np.arange(10)) % len(t)
rows = []
for model, cap in [
    ("fixed", 500000),
    ("monthly", 2000000),
    ("adaptive", 1000000),
    ("adaptive", 2000000),
    ("adaptive", 2500000),
]:
    cash = np.full(n, 500000.0)
    saved = np.zeros(n)
    peak = cash.copy()
    dd = np.zeros(n)
    paused = np.zeros(n, bool)
    invalid = paused.copy()
    for month in paths:
        size = cash.copy() if model != "fixed" else np.full(n, 500000.0)
        idx = np.clip(np.rint(size / 50000).astype(int), 1, len(scale) - 1)
        for j in month.T:
            draw = 1 - (cash + saved) / peak
            tier = 3
            if model == "adaptive":
                paused |= (draw >= 0.15) & ~invalid
                tier = np.where(draw < 0.05, 2, np.where(draw < 0.10, 1, 0))
            result = bank[tier, idx, j]
            invalid |= ((result[:, 2] > 0) | (cash + result[:, 1] < 0)) & ~paused
            cash += np.where(paused | invalid, 0, result[:, 0])
            peak = np.maximum(peak, cash + saved)
            dd = np.maximum(dd, 1 - (cash + saved) / peak)
        if model != "fixed":
            draw = 1 - (cash + saved) / peak
            frac = (
                np.where(draw < 0.05, 0, np.where(draw < 0.10, 0.5, 1))
                if model == "adaptive"
                else 0
            )
            payout = np.maximum(cash - cap, np.maximum(cash - size, 0) * frac)
            saved += payout
            cash -= payout
    rows.append(
        {
            "model": model,
            "cap": cap,
            "failed_pct": invalid.mean() * 100,
            "pause_pct": paused.mean() * 100,
            "median": np.median((cash + saved)[~invalid]),
            "dd95": np.percentile(dd[~invalid], 95) * 100,
        }
    )
r = pd.DataFrame(rows)
print(r.round(2).to_string(index=False))
r.to_csv(out / "simulation.csv", index=False)
