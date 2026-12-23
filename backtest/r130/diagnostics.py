"""Paired cash comparison and risk diagnostics."""

import sys
from pathlib import Path

import pandas as pd
from replay import metrics

out = Path(sys.argv[1])
t = pd.read_csv(out / "primary_75_0.05.csv", parse_dates=["date"])
valid = t.delay.ge(0)
print("same-date cash/puts", valid.sum(), t.loc[valid, ["cash", "puts"]].sum().to_dict())
print(
    "median/max premium",
    t.paid.median(),
    t.paid.max(),
    "delayed",
    t.delay.gt(2).sum(),
    "missing",
    t.delay.lt(0).sum(),
)
pairs = []
for name, mask in [
    ("all_cash", t.cash.notna()),
    ("no_chain_cash", t.expiry.isna()),
    ("paired_cash", valid),
    ("paired_puts", valid),
    ("primary_puts", t.cash.notna()),
    ("primary_hybrid", t.cash.notna()),
]:
    source = name.split("_")[-1]
    p = t[source].where(mask, 0)
    row = metrics(t, p.to_numpy())
    row.update(
        label=name,
        profitable_months=(p.groupby(t.date.dt.to_period("M")).sum() > 0).sum(),
        worst_trade=p.min(),
        wins=(p > 0).sum(),
        trades=(p != 0).sum(),
    )
    pairs.append(row)
pd.DataFrame(pairs).to_csv(out / "comparison.csv", index=False)
grids = pd.concat([pd.read_csv(path) for path in out.glob("grid_*.csv")], ignore_index=True)
if len(grids) != 10080:
    raise ValueError("scenario count")
for strategy in ["puts", "hybrid"]:
    s = grids[grids.strategy == strategy]
    valid = s[(s.missing == 0) & (s.dd <= pairs[0]["dd"]) & (s.puts > 0)]
    base = valid[(valid.bps == 75) & (valid.rate == 0.05)]
    print(
        strategy,
        "passes",
        sum(valid.floor > 30),
        "base max floor",
        base.floor.max(),
        "all settings max floor",
        valid.floor.max(),
    )
    print("unrestricted max annual minimum", s.floor.max())
    cols = [
        "strike",
        "mode",
        "exit",
        "dte",
        "liq",
        "puts",
        "missing",
        "late",
        "floor",
        "dd",
        "net",
        "train",
    ] + [f"r{y}" for y in range(2021, 2027)]
    print(base.nlargest(1, "floor")[cols].round(2).to_string(index=False))
    print("training winner at least 10 purchases per train year")
    keys = ["strike", "mode", "exit", "dte", "liq"]
    p = grids[(grids.strategy == "puts") & (grids.bps == 75) & (grids.rate == 0.05)]
    enough = p[["n2021", "n2022", "n2023"]].min(axis=1) >= 10
    print(
        base.merge(p.loc[enough, keys], on=keys)
        .nlargest(1, "train")[cols]
        .round(2)
        .to_string(index=False)
    )
# Cross-stress the cash leg, including no-chain fallback.
stress = pd.read_csv(Path(sys.argv[2]), parse_dates=["dt"]).rename(
    columns={"dt": "date", "net": "stressed_cash"}
)
hard = pd.read_csv(out / "primary_110_0.05.csv", parse_dates=["date"]).merge(
    stress[["date", "symbol", "stressed_cash"]], on=["date", "symbol"], validate="1:1"
)
if len(hard) != 537:
    raise ValueError("stress cash coverage")
hard["stressed_hybrid"] = hard.puts + hard.stressed_cash.where(hard.expiry.isna(), 0)
hard_rows = []
for source in ["stressed_cash", "puts", "stressed_hybrid"]:
    row = metrics(hard, hard[source].to_numpy())
    row["strategy"] = source
    hard_rows.append(row)
pd.DataFrame(hard_rows).to_csv(out / "joint_stress.csv", index=False)
