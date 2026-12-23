"""Post-hoc direction attribution and a fixed one-minute latency stress."""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
from simulate import atr_path, panel, settle, stream

base, early, dest = map(Path, sys.argv[1:])
trades = pd.concat(
    [pd.read_csv(early / f"trades{y}.csv") for y in (2024, 2025, 2026)], ignore_index=True
)
chosen = trades.query("time==930 and rule=='against' and exit=='target'").copy()
chosen["year"] = chosen.date.str[:4]
chosen["month"] = chosen.date.str[:7]
chosen["half"] = chosen.year + "H" + ((chosen.date.str[5:7].astype(int) - 1) // 6 + 1).astype(str)
chosen.groupby(["year", "side"]).agg(
    n=("net5", "size"),
    gross=("gross", "sum"),
    net0=("net0", "sum"),
    net2=("net2", "sum"),
    net5=("net5", "sum"),
    net10=("net10", "sum"),
    net15=("net15", "sum"),
).to_csv(dest / "directions.csv", float_format="%.4f")
shorts = chosen[chosen.side == -1].sort_values("date")
shorts.groupby("half")[["net2", "net5", "net10"]].sum().to_csv(
    dest / "short_halves.csv", float_format="%.4f"
)
shorts.groupby("month")[["net2", "net5", "net10"]].sum().to_csv(
    dest / "short_months.csv", float_format="%.4f"
)
lookup = {r.date: r for r in shorts.itertuples()}
previous = {}
rows = []
coverage = []
for year in (2024, 2025, 2026):
    for day, frame in stream(base / f"bars{year}.parquet"):
        symbols, matrix, _ = panel(frame)
        coverage.append(
            (
                day,
                len(symbols),
                len(previous),
                np.isfinite(matrix[:, 374, 3]).sum(),
                np.isfinite(matrix[:, 359, 3]).sum(),
            )
        )
        r = lookup.get(str(day))
        if r:
            bars = matrix[list(symbols).index(r.symbol)]
            risk = max(1, 1.5 * atr_path(bars, previous[r.symbol])[2])
            for start in [16, 17]:
                a = bars[start, 0]
                q = min(int(100000 // (a * 1.0015)), int(500 // risk))
                stop = round(a + risk, 2)
                target = a - 2 * risk
                b = bars[355, 0]
                for o, h, low, _, _ in bars[start:355]:
                    if h >= stop:
                        b = max(o, stop)
                        break
                    if low <= target:
                        b = target
                        break
                if start == 16 and (
                    abs(r.fill - b) > 0.0001 or r.qty != q or abs(a - r.entry) > 0.0001
                ):
                    raise ValueError("Failed original fill reconstruction")
                rows.append(
                    (str(day), year, start, settle(a, b, q, -1, 5)[0], settle(a, b, q, -1, 10)[0])
                )
        previous = {
            sym: z[-70:].copy()
            for sym, z in zip(symbols, matrix, strict=True)
            if np.isfinite(z).all()
        }
if len(rows) != 2 * len(shorts):
    raise ValueError("Missing reconstruction")
stress = pd.DataFrame(rows, columns=["date", "year", "minute", "net5", "net10"])
stress.groupby(["year", "minute"])[["net5", "net10"]].sum().to_csv(
    dest / "latency.csv", float_format="%.4f"
)
coverage = pd.DataFrame(coverage, columns=["date", "symbols", "complete_prior", "at1529", "at1514"])
coverage["month"] = coverage.date.astype(str).str[:7]
coverage.groupby("month")[["symbols", "complete_prior", "at1529", "at1514"]].median().to_csv(
    dest / "session_quality.csv"
)
rng = np.random.default_rng(849)
for bp in (5, 10):
    x = shorts.groupby("month")[f"net{bp}"].sum().to_numpy()
    print(
        bp,
        "active-month bootstrap",
        np.percentile(rng.choice(x, (10000, len(x))).sum(axis=1), [2.5, 97.5]),
    )
