"""Exploratory: reduce weak signals at the end of the existing one-minute buffer."""

from itertools import product

import numpy as np
import pandas as pd
from study import base, c, h, ids, k, lows, metrics, out, paths, side, t, v


def conditions():
    mark = c[ids, k]
    prior = c[ids, k - 1]
    vw = np.nansum(np.where(np.arange(360) <= k[:, None], c * v, 0), axis=1) / np.maximum(
        1, np.nansum(np.where(np.arange(360) <= k[:, None], v, 0), axis=1)
    )
    for name, test in [
        ("follow", mark < prior),
        ("stable", mark <= prior * 1.003),
        ("vwap", mark < vw),
        ("red", mark < (h[ids, k] + lows[ids, k]) / 2),
    ]:
        for cap, weak in product(
            [1e6, 1.125e6, 1.25e6], [0, 250000, 500000, 750000, 875000, 1000000]
        ):
            if weak >= cap:
                continue
            yield (
                name,
                cap,
                weak,
                np.where((side < 0) & (base > 1e6), np.where(test, cap, weak), base),
            )


def evaluate(bp, rate):
    cfg = list(conditions())
    data = {
        size: paths(np.full(len(t), size), 0, bp, rate)
        for size in [250000, 500000, 750000, 875000, 1000000, 1125000, 1250000]
    }
    rows = []
    for _, _, _, sizes in cfg:
        z = np.zeros((len(t), 8))
        for size, a in data.items():
            z[sizes == size] = a[sizes == size]
        rows.append(z)
    return pd.concat(
        [
            pd.DataFrame([x[:3] for x in cfg], columns=["rule", "cap", "weak"]),
            metrics(np.array(rows)),
        ],
        axis=1,
    ).assign(bp=bp, rate=rate)


if __name__ == "__main__":
    a = pd.concat(
        [
            evaluate(bp, rate)
            for bp, rate in [
                (10, 0.025),
                (10, 0.02),
                (10, 0.05),
                (12, 0.025),
                (15, 0.025),
                (15, 0.05),
            ]
        ]
    )
    a.to_csv(out / "buffer_grid.csv", index=False)
    best = a[
        (a.bp == 10)
        & (a.rate == 0.025)
        & a.allok
        & (a.allr >= 50)
        & (a.alld < 20)
        & (a.allworst < 65275)
    ]
    print(
        best.nsmallest(5, "alld")[
            ["rule", "cap", "weak", "allr", "alld", "allworst", "allloss", "net"]
        ]
    )
