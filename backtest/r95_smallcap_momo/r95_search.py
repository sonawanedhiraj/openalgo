# ruff: noqa  -- one-off research script, kept as run
"""R95 step 3 - search: filters (known at 09:30) x entry x stop x exit, scored on IS (2024-12-12..2025-12-11) and
VALIDATION (2025-12-12..2026-12-11) separately. Selection rule (fixed before looking): n>=40 in IS and n>=30 in VAL,
mean R > 0 in both, rank by min(t_IS, t_VAL). Output data/search_main.csv + top configs printed."""

import itertools

import duckdb
import numpy as np
import pandas as pd

tr = duckdb.sql("SELECT * FROM read_parquet('data/trades_main.parquet')").df()
ev = duckdb.sql("SELECT * FROM read_parquet('data/events_feat_main.parquet')").df()
ev["d"] = pd.to_datetime(ev.d)
ev["k"] = np.arange(len(ev))
ev["half"] = np.where(ev.d < "2025-12-12", "IS", "VAL")
FILT = {
    "gap": {"g3": ev.gap >= 0.03, "g5": ev.gap >= 0.05, "g7": ev.gap >= 0.07, "g0": ev.gap >= -1},
    "r15": {
        "any": ev.r15 > -1,
        "r5": ev.r15 >= 0.05,
        "r7": ev.r15 >= 0.07,
        "r7_10": ev.r15.between(0.07, 0.10),
        "r10": ev.r15 >= 0.10,
        "r3_7": ev.r15.between(0.03, 0.07),
    },
    "vr": {"v0": ev.vratio > -1, "v2": ev.vratio >= 2, "v4": ev.vratio >= 4},
    "tape": {"any": ev.tape15 > -1, "up": ev.tape15 > 0},
    "cpos": {"any": ev.cpos > -1, "c5": ev.cpos >= 0.5, "c7": ev.cpos >= 0.7},
    "croom": {"any": ev.croom > -9, "room5": ev.croom >= 0.05},
}
for f in FILT.values():
    for kk in f:
        f[kk] = f[kk].fillna(False).values
tr = tr.merge(ev[["k", "half", "d", "symbol"]], on="k")
tr["cfg"] = tr.entry + "|" + tr.stop + "|" + tr.exit
cfgs = tr.cfg.unique()
ci = {c: i for i, c in enumerate(cfgs)}
tr["ci"] = tr.cfg.map(ci)
tr["isv"] = (tr.half == "VAL").astype(int)
K, R, CI, HV = tr.k.values, tr.R.values, tr.ci.values, tr.isv.values
out = []
names = list(FILT)
for combo in itertools.product(*[list(FILT[n].items()) for n in names]):
    m = np.ones(len(ev), bool)
    for _, mask in combo:
        m &= mask
    if m.sum() < 60:
        continue
    sel = m[K]
    ci_, hv_, r_ = CI[sel], HV[sel], R[sel]
    idx = ci_ * 2 + hv_
    n = np.bincount(idx, minlength=len(cfgs) * 2)
    s1 = np.bincount(idx, r_, len(cfgs) * 2)
    s2 = np.bincount(idx, r_**2, len(cfgs) * 2)
    n = n.reshape(-1, 2)
    s1 = s1.reshape(-1, 2)
    s2 = s2.reshape(-1, 2)
    with np.errstate(divide="ignore", invalid="ignore"):
        mu = s1 / n
        sd = np.sqrt(np.maximum(s2 / n - mu**2, 0)) * np.sqrt(n / np.maximum(n - 1, 1))
        t = mu / sd * np.sqrt(n)
    good = (n[:, 0] >= 40) & (n[:, 1] >= 30) & (mu[:, 0] > 0) & (mu[:, 1] > 0)
    for j in np.nonzero(good)[0]:
        out.append(
            dict(
                filters="|".join(f"{nm}={kk}" for nm, (kk, _) in zip(names, combo)),
                cfg=cfgs[j],
                n_is=n[j, 0],
                R_is=mu[j, 0],
                t_is=t[j, 0],
                n_val=n[j, 1],
                R_val=mu[j, 1],
                t_val=t[j, 1],
            )
        )
res = pd.DataFrame(out)
n_tested = len(cfgs) * np.prod([len(v) for v in FILT.values()])
print("configs tested ~", n_tested, "| passing both halves:", len(res), flush=True)
if len(res):
    res["score"] = res[["t_is", "t_val"]].min(axis=1)
    res = res.sort_values("score", ascending=False)
    res.to_csv("data/search_main.csv", index=False)
    pd.set_option("display.width", 250)
    pd.set_option("display.max_colwidth", 80)
    print(res.head(40).round(3).to_string(index=False))
    # robustness: which entry/stop/exit families dominate the top 200
    top = res.head(200).copy()
    top[["entry", "stop", "exit"]] = top.cfg.str.split("|", expand=True)
    for col in ["entry", "stop", "exit"]:
        print(top[col].value_counts().head(6).to_string(), "\n")
# unfiltered baseline by entry x exit (all events)
base = tr.groupby(["entry", "stop", "exit", "half"]).R.agg(["count", "mean"]).unstack("half")
print(base.sort_values(("mean", "IS"), ascending=False).head(15).round(3))
print("BACKTEST_FINISHED")
