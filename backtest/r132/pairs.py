"""Exploratory early bounce, then late recovery only on dates without early signal."""

from itertools import product

import numpy as np
import pandas as pd
from study import account, bank, dates, evaluate, late, out, p, summarize, tiers, u


def order(rule, q, s, mode, tier):
    ids = q[(q.rule == rule) & (q["rank"] == 0)].id
    idx = (
        pd.Series(u.index.get_indexer(ids) + 1, index=u.loc[ids, "dt"])
        .reindex(dates, fill_value=0)
        .to_numpy()
    )
    size = np.r_[0, tiers(u)[tier]][idx]
    if mode == "idle":
        size = np.where(s.level == 0, size, 0)
    if mode == "shared":
        size = np.where(
            np.r_[[None], u.symbol.to_numpy()][idx] == s.symbol.to_numpy(),
            0,
            np.minimum(size, 5 - s.level.to_numpy(int)),
        )
    return idx, size


def run():
    s = account(10, 0.025)
    # single-leg models, precomputed net and reserve paths
    results = []
    for k, q, rules, settings in [
        (
            5,
            p,
            ["bounce_0.03_rv", "bounce_0.03_v5"],
            [(3, 0, 315), (1.5, 6, 315), (2.5, 8, 315), (3, 10, 315)],
        ),
        (
            15,
            late,
            ["recover_v5", "recover_rv"],
            [(2, 4, 315), (1.5, 6, 315), (2.5, 8, 315), (3, 0, 315)],
        ),
    ]:
        ids = np.unique(u.index.get_indexer(q[q.rule.isin(rules)].id))
        mapping = np.zeros(len(u) + 1, int)
        mapping[ids + 1] = np.arange(len(ids)) + 1
        records = bank(ids, k, 10, 0.025, settings, range(1, 6))
        paths = []
        for rule, tier, config in product(rules, tiers(u), settings):
            legs = []
            for mode in ["solo", "shared", "idle"]:
                idx, size = order(rule, q, s, mode, tier)
                a = evaluate([(size[None, :], mapping[idx][None, :])], records[config], False, s)
                legs.append(np.array(a)[:, 0])
            paths.append((rule, tier, config[0], config[1], idx > 0, np.array(legs)))
        results.append(paths)
    rows = []
    for first in results[0]:
        arr = np.stack([np.where(first[4], first[5], second[5]) for second in results[1]])
        a = summarize(arr[:, 0].transpose(1, 0, 2), "L")
        for j, route in [(1, "shared"), (2, "idle")]:
            orders = arr[:, j] + np.array(
                [s.net, s.adverse - 65000 * s.level, s.residual, (s.qty > 0).astype(int)]
            )
            b = summarize(orders.transpose(1, 0, 2), "C")
            meta = pd.DataFrame(
                [(*first[:4], *second[:4], route) for second in results[1]],
                columns=[
                    "rule",
                    "tier",
                    "sl",
                    "tp",
                    "late",
                    "late_tier",
                    "late_sl",
                    "late_tp",
                    "route",
                ],
            )
            rows.append(pd.concat([meta, a, b], axis=1))
    a = pd.concat(rows, ignore_index=True)
    a.to_csv(out / "pairs.csv", index=False)
    valid = a[a.Lallok & a.Callok]
    print(len(a), len(valid), valid.Lfullr.max())
    best = valid[(valid.Calld < 20) & (valid.Cfullg > 65) & (valid.Lalld < 20) & (valid.Lfullr > 0)]
    print(
        best.nlargest(5, "Cfullr")[
            list(a.columns[:9])
            + ["Lfullr", "Lfulld", "Lfullg", "Cfullr", "Calld", "Cfullg", "Cr2026", "Lr2026"]
        ]
        .round(2)
        .to_string(index=False)
    )


if __name__ == "__main__":
    run()
