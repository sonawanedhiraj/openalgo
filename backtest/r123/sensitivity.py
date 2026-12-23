"""Coverage sensitivity: use the 15:14 close as a previous-session proxy throughout."""

import sys
from collections import deque
from pathlib import Path

import numpy as np
import pandas as pd
from early import select
from simulate import CUTOFF, panel, simulate, stream


def short_pick(picks):
    # Rank both directions first. Never substitute the runner-up.
    for rule, i, s in picks:
        if rule == "against":
            return i if s == -1 else None
    return None


def run(base, dest):
    history = deque(maxlen=20)
    previous = {}
    results = []
    for year in (2024, 2025, 2026):
        for date, frame in stream(base / f"bars{year}.parquet"):
            symbols, bars, _ = panel(frame)
            volume = pd.Series(bars[:, :15, 4].sum(axis=1), index=symbols)
            if len(history) >= 10:
                x = pd.concat(history, axis=1).reindex(symbols)
                median = x.median(axis=1).where(x.count(axis=1) >= 10)
                prior = np.array(
                    [previous[sym][:3] if sym in previous else (np.nan,) * 3 for sym in symbols]
                )
                n, picks = select(bars, np.column_stack([prior, median.to_numpy()]), 15)
                i = short_pick(picks)
                row = {
                    "date": date,
                    "eligible": n,
                    "filled": 0,
                    "missing": 0,
                    "net2": 0.0,
                    "net5": 0.0,
                    "net10": 0.0,
                    "net15": 0.0,
                }
                if i is not None:
                    if np.isfinite(bars[i, 15 : CUTOFF + 1]).all():
                        for r in simulate(bars[i], 15, -1, previous[symbols[i]][3]):
                            if r["exit"] == "target":
                                row.update(
                                    filled=1,
                                    net2=r["net2"],
                                    net5=r["net5"],
                                    net10=r["net10"],
                                    net15=r["net15"],
                                )
                    else:
                        row["missing"] = 1
                results.append(row)
            history.append(volume)
            previous = {
                sym: (z[359, 3], z[:360, 1].max(), z[:360, 2].min(), z[290:360].copy())
                for sym, z in zip(symbols, bars, strict=True)
                if np.isfinite(z[:360]).all()
            }
        print(year, flush=True)
    df = pd.DataFrame(results)
    df["month"] = df.date.astype(str).str[:7]
    df["usable"] = (df.eligible >= 50).astype(int)
    df.groupby("month")[
        ["usable", "filled", "missing", "net2", "net5", "net10", "net15"]
    ].sum().to_csv(dest / "coverage_stress.csv", float_format="%.4f")
    print(
        df.groupby(df.month.str[:4])[
            ["usable", "filled", "missing", "net2", "net5", "net10", "net15"]
        ]
        .sum()
        .to_string()
    )


if __name__ == "__main__":
    run(Path(sys.argv[1]), Path(sys.argv[2]))
