"""Post-selection checks. Do not treat these as independent validation."""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
from replay import cash

folder, dest = map(Path, sys.argv[1:])
t = pd.read_parquet(folder / "trades.parquet")
t = t[(t.expiry >= 8) & (t.prints >= 3) & (t.prelots >= 10) & (t.exit == "30m")].copy()
t["net"], t["fee"] = cash(t.premium, t.proceeds, 1.47)
t["month"] = t.day.dt.strftime("%Y-%m")
t["outlay"] = t.premium * 1.00735 * (1 + 0.000356301 * 1.18 + 0.00003) + 23.6
common = t.pivot(index="day", columns="name", values="net").dropna()
print("Common sessions", len(common), common.sum())
common.groupby(common.index.year).sum().to_csv(dest / "common.csv", float_format="%.4f")
lead = t[t.name == "ITM1"].copy()
if len(lead) != 74 or lead.net.isna().any() or lead.day.duplicated().any():
    raise ValueError("Candidate snapshot changed")
lead["win"] = lead.net > 0
lead["late"] = lead.delay > 2
lead["gross"] = lead.proceeds - lead.premium
lead["friction"] = (lead.proceeds + lead.premium) * 0.00735
lead["over20"] = lead.outlay > 20000
monthly = lead.groupby("month").agg(
    trades=("day", "size"),
    net=("net", "sum"),
    stock5=("stock5", "sum"),
    maximum_cash=("outlay", "max"),
    late=("late", "sum"),
)
monthly.to_csv(dest / "monthly.csv", float_format="%.4f")
print(
    "Outlay",
    lead.outlay.median(),
    lead.outlay.max(),
    lead.over20.sum(),
    "months",
    len(monthly),
    (monthly.net > 0).sum(),
)
print(
    "Concentration",
    lead.net.sum() - lead.nlargest(3, "net").net.sum(),
    lead.net.sum() - lead.groupby("symbol").net.sum().max(),
)
print("Win/loss means", lead.groupby("win").net.mean())
print(lead.groupby(["year", "late"]).net.agg(["sum", "size"]))
rng = np.random.default_rng(855)
print(
    "Month bootstrap",
    np.quantile(
        rng.choice(monthly.net.to_numpy(), (10000, len(monthly))).sum(axis=1), [0.025, 0.975]
    ),
)
print("Trade check", lead.iloc[0][["gross", "fee", "friction", "net"]])
print("Max delayed exit", lead.delay.max())
lead.groupby("year").agg(
    trades=("net", "size"),
    net=("net", "sum"),
    gross=("gross", "sum"),
    fees=("fee", "sum"),
    spread=("friction", "sum"),
    median_cash=("outlay", "median"),
    maximum_cash=("outlay", "max"),
    best=("net", "max"),
    late=("late", "sum"),
).to_csv(dest / "annual.csv", float_format="%.4f")
