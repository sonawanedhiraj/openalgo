import hashlib
import sys
from pathlib import Path

import numpy as np
import pandas as pd

out, source, dest = map(Path, sys.argv[1:4])
dest.mkdir(exist_ok=True)
if (
    hashlib.sha256((out / "risk4.csv").read_bytes()).hexdigest()
    != "ee2b25de7bc9319d0f0cfd4dba3662513be0494625286724e9be37714ac31e0f"  # pragma: allowlist secret  (ledger SHA256)
):
    raise ValueError("lock")

import duckdb

root = Path(sys.argv[4])
f = pd.read_csv(out / "risk4.csv", parse_dates=["date"])
hist = (
    pd.read_csv(root / "backtest/redbar_fno_2021/index_daily.csv", parse_dates=["d"])
    .set_index("d")
    .close
)
with duckdb.connect(str(root / "db/historify_pre_restore_20261212.duckdb"), read_only=True) as db:
    recent = db.sql(
        """select to_timestamp(timestamp+19800) at time zone 'UTC' as d,close from market_data where symbol='NIFTY' and interval='D' and exchange='NSE_INDEX' order by timestamp"""
    ).df()
recent.d = recent.d.dt.normalize()
index = pd.concat([hist, recent.set_index("d").close.loc["2024-01-01":]]).sort_index()

reg = pd.DataFrame(
    {
        "trend": index > index.rolling(20).mean(),
        "vol": index.pct_change().rolling(20).std() * np.sqrt(252),
        "move": index.pct_change(),
    }
)
reg = (
    reg.reindex(reg.index.union(pd.DatetimeIndex(f.date)))
    .ffill()
    .shift()
    .reindex(f.date)
    .reset_index(drop=True)
)
f["vol"] = pd.cut(reg.vol, [0, 0.12, 0.2, np.inf], labels=["quiet", "medium", "high"])
f["trend"] = reg.trend
f["shock"] = reg.move.abs() >= 0.015
f = f[f.qty > 0].copy()
sign = np.where(f.side == "long", 1, -1)
entry = f.qty * f.entry
slip = 0.001 * (entry / (1 + 0.001 * sign) + (entry + sign * (f.net + f.fee)) / (1 - 0.001 * sign))
cost = slip + f.fee
print("slippage", slip.sum(), "missing", f.vol.isna().sum())
p = []
for key in ["vol", "trend", "shock", "side"]:
    a = (
        f.groupby(key, observed=True, dropna=False)
        .net.agg(["size", "sum", "mean", "min"])
        .reset_index()
        .rename(columns={key: "bucket"})
    )
    p.append(a.assign(feature=key))
q = pd.concat(p)
q.to_csv(dest / "regimes.csv", index=False)
print(q.round(2))
rng = np.random.default_rng(133)
null = rng.choice([-1, 1], size=(10000, len(f))) @ (f.net + cost).to_numpy() - cost.sum()
print("random sign control", np.percentile(null, [5, 50, 95]), (null >= f.net.sum()).sum())
