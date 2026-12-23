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
from itertools import combinations

from scipy.stats import kurtosis, norm, skew

f = pd.read_csv(out / "risk4.csv", parse_dates=["date"])
f = f[f.qty > 0]
a = f.net.to_numpy()
room = f.room.to_numpy()
rng = np.random.default_rng(133135)
rows = []
n = round((f.date.dt.year < 2026).sum() / 5)
for name, block, size in [
    ("permutation", 0, len(a)),
    ("full10", 10, len(a)),
    ("iid", 1, n),
    ("block5", 5, n),
    ("block10", 10, n),
    ("block20", 20, n),
    ("miss10", 10, n),
    ("miss10win", 10, n),
    ("loss125", 10, n),
    ("combined", 10, n),
    ("forced10", 10, n),
    ("forced15", 10, n),
    ("forced20", 10, n),
]:
    data = []
    for _batch in range(40):
        if block:
            ids = (
                (rng.integers(len(a), size=(250, -(-size // block), 1)) + np.arange(block)) % len(a)
            ).reshape(250, -1)[:, :size]
        else:
            ids = rng.permuted(np.tile(np.arange(size), (250, 1)), axis=1)
        if name.startswith("forced"):
            k = int(name[6:])
            ids[:, :k] = rng.choice(np.flatnonzero(a < 0), (250, k))
        x = a[ids]
        margin = room[ids]
        if name.startswith("miss") or name == "combined":
            miss = (rng.random(x.shape) < 0.1) & ((x > 0) | (name == "miss10"))
            x[miss] = margin[miss] = 0
        if name in ("loss125", "combined"):
            margin += np.minimum(x, 0) * 0.25
            x[x < 0] *= 1.25
        cash = 500000 + x.cumsum(1)
        dd = 100 * (1 - cash / np.maximum.accumulate(np.maximum(cash, 500000), axis=1)).max(1)
        streak = np.arange(1, size + 1)
        loss = (streak - np.maximum.accumulate(np.where(x >= 0, streak, 0), axis=1)).max(1)
        data.append(np.column_stack([x.sum(1) / 5000, dd, (cash - x + margin).min(1), loss]))
    roi, dd, slack, loss = np.vstack(data).T
    rows.append(
        dict(
            case=name,
            n=size,
            p05=np.percentile(roi, 5),
            median=np.median(roi),
            negative=100 * np.mean(roi < 0),
            over50=100 * np.mean(roi > 50),
            dd50=np.median(dd),
            dd95=np.percentile(dd, 95),
            dd99=np.percentile(dd, 99),
            margin=100 * np.mean(slack < 0),
            streak95=np.percentile(loss, 95),
            **{f"dd{k}pct": 100 * np.mean(dd >= k) for k in [20, 30, 50]},
            **{f"streak{k}": 100 * np.mean(loss >= k) for k in [10, 15, 20]},
        )
    )
r = pd.DataFrame(rows)
r.to_csv(dest / "mc.csv", index=False)
print(r.iloc[:, :14].round(2).to_string(index=False))
z = np.load(dest / "private.npz")
x = np.unique(z["mon"][z["ok"]].round(2), axis=0)
target = z["mon"][z["idx"]]


def sr(x):
    return x.mean(1) / x.std(1, ddof=1)


splits = []
for train in combinations(range(10), 5):
    mask = np.repeat(np.isin(np.arange(10), train), 6)
    j = sr(x[:, mask]).argmax()
    test = sr(x[:, ~mask])
    splits.append(
        (str(train), j, test[j], np.mean(test < test[j]) + 0.5 * np.mean(test == test[j]))
    )
s = pd.DataFrame(splits, columns=["train", "id", "test_sr", "rank"])
s.to_csv(dest / "splits.csv", index=False)
k = len(x)
ref = sr(x).std(ddof=1) * (0.42278 * norm.ppf(1 - 1 / k) + 0.57722 * norm.ppf(1 - 1 / (k * np.e)))
v = sr(target[None, :])[0]
dsr = norm.cdf(
    (v - ref)
    * np.sqrt(59 / (1 - skew(target) * v + (kurtosis(target, fisher=False) - 1) * v * v / 4))
)
print("unique, PBO, ref, SR, DSR", k, (s["rank"] <= 0.5).mean(), ref, v, dsr)
