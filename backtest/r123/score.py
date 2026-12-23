"""Summarize all frozen specifications. No optimization on validation/test."""

import sys
from pathlib import Path

import numpy as np
import pandas as pd

root = Path(sys.argv[1])
dest = Path(sys.argv[2])
dest.mkdir(exist_ok=True, parents=True)
years = [2024, 2025, 2026]
audit = pd.concat([pd.read_csv(root / f"audit{y}.csv") for y in years])
df = pd.concat([pd.read_csv(root / f"trades{y}.csv") for y in years], ignore_index=True)
keys = ["rule", "time", "slot", "exit"]
df["year"] = df.date.str[:4].astype(int)
df["month"] = df.date.str[:7]
if (
    df.duplicated(keys + ["date"]).any()
    or len(df) != 3 * (audit.selected - audit.missing - audit.zero).sum()
):
    raise ValueError("Trade count mismatch")
if (
    not np.allclose(df.net10, df.gross - df.fees - df.slip)
    or (df.entry * df.qty * 1.0015 > 100000.01).any()
):
    raise ValueError("Cost or capital check failed")
if not (df[["net0", "net2", "net5", "net10", "net15"]].diff(axis=1).iloc[:, 1:] < 0).all().all():
    raise ValueError("Slippage ordering")
rng = np.random.default_rng(849)
blocks = rng.integers(0, 12, (10000, 12))
result = []
for key, g in df.groupby(keys):
    g = g.sort_values("date")
    row = dict(zip(keys, key, strict=True))
    profits = g.net10.to_numpy()
    curve = np.r_[0, profits.cumsum()]
    row.update(
        n=len(g),
        gross=g.gross.sum(),
        fees=g.fees.sum(),
        slip=g.slip.sum(),
        win_pct=100 * (profits > 0).mean(),
        drawdown=max(np.maximum.accumulate(curve) - curve),
        positive_months=(g.groupby("month").net10.sum() > 0).sum(),
        ex_best_symbol=g.net10.sum() - g.groupby("symbol").net10.sum().max(),
    )
    for bp in [0, 2, 5, 10, 15]:
        row[f"net{bp}"] = g[f"net{bp}"].sum()
    row["break_even_bp"] = 2 * row["net0"] / (row["net0"] - row["net2"])
    for y in years:
        gy = g[g.year == y]
        row[f"n{y}"] = len(gy)
        row[f"p{y}"] = gy.net10.sum()
        row[f"ex_best{y}"] = gy.net10.sum() - gy.net10.max()
        for half in (1, 2):
            row[f"{y}H{half}"] = gy.loc[
                ((gy.month.str[-2:].astype(int) - 1) // 6 + 1) == half, "net10"
            ].sum()
    months = (
        g[g.year == 2026]
        .groupby("month")
        .net10.sum()
        .reindex([f"2026-{m:02}" for m in range(1, 13)], fill_value=0)
    )
    boot = months.to_numpy()[blocks].sum(axis=1)
    row["lower26"], row["upper26"] = np.quantile(boot, [0.025, 0.975])
    row["pass_gate"] = (
        all(row[f"n{y}"] >= 30 and row[f"ex_best{y}"] > 0 and row[f"p{y}"] > 0 for y in years)
        and row["lower26"] > 0
        and row["net15"] > 0
    )
    result.append(row)
r = pd.DataFrame(result)
r["rank2024"] = r.p2024.where(r.n2024 >= 30).rank(ascending=False, method="first")
r.sort_values("rank2024").to_csv(dest / "grid.csv", index=False, float_format="%.4f")
df.groupby(keys + ["month"]).agg(
    trades=("net10", "size"), net10=("net10", "sum"), net5=("net5", "sum"), net15=("net15", "sum")
).to_csv(dest / "monthly.csv", float_format="%.4f")
audit.to_csv(dest / "coverage.csv", index=False)
print("rules", len(r), "qualify", r.pass_gate.sum())
print(audit.groupby(audit.date.str[:4])[["selected", "missing", "zero"]].sum())
print("trades", len(df), "days", audit.date.nunique())
