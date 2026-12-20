# ruff: noqa  -- one-off research script, kept as run
import pandas as pd, numpy as np, sys

R = "C:/workspace/ai-trade-agent/research_db/r105/"


def stats(v, label, d):
    v = v.astype(float)
    m = v.groupby(d.str[:7]).sum()
    eq = v.cumsum()
    dd = (eq - eq.cummax()).min()
    print(
        f"{label:22s} n{len(v):4d} net{v.sum():10.0f} mean{v.mean():7.0f} win{(v > 0).mean() * 100:5.1f}% ex3{v.sum() - v.nlargest(3).sum():10.0f} DD{dd:9.0f} green{(m > 0).sum()}/{len(m)} t{v.mean() / v.std() * len(v) ** 0.5:5.2f}"
    )


print("HOLDOUT 1: 2026 real Dhan puts")
for r in ["ALL", *"ABCDE"]:
    e = pd.read_csv(f"{R}out_{r}/r104_all_signals_eval.csv.gz", low_memory=False)
    t = e[e.taken.astype(str).eq("True")].sort_values("t_in")
    p = t[t.real10.notna()]
    print(
        r, "taken", len(t), "priced", len(p), "still not_fetched", (e.skip == "not_fetched").sum()
    )
    for c in ("real5", "real10", "real20"):
        stats(p[c], f"  {r} {c}", p.date)
    if r != "ALL":
        print(
            "    months", {k[5:]: int(v) for k, v in p.groupby(p.date.str[:7]).real10.sum().items()}
        )
