"""Paired monthly net results and marginal economics. No parameter tuning."""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
from portfolio import load, run

folder = Path(sys.argv[2])
data = load(Path(sys.argv[1]))
g = pd.read_csv(folder / "grid.csv")
keys = ["mode", "cap", "slots", "limit", "budget"]
main = g.query("bp==5 and cut==375")
baseline = tuple(main.query("cap==1").iloc[0][keys])
picked = tuple(
    main.query("cap>1 and budget not in ['higher','spare']").nlargest(1, "y2024").iloc[0][keys]
)
best = tuple(main.query("cap>1").nlargest(1, "net").iloc[0][keys])
samples = {
    "baseline": baseline,
    "train": picked,
    "pooled": best,
    "sequential": ("after_open", 2, 1, 355, "equal"),
    "spare": ("open_gate", 2, 2, 355, "spare"),
}
print(samples)
month = []
extra = []
rng = np.random.default_rng(851)
for cut, scans in data.items():
    for bp in [5, 10]:
        for label, spec in samples.items():
            df = run(scans, spec, bp, details=True)
            expected = g[(g.cut == cut) & (g.bp == bp) & (g[keys] == list(spec)).all(axis=1)]
            if len(expected) != 1 or abs(df.net.sum() - expected.net.iloc[0]) > 0.01:
                raise ValueError("Detail mismatch")
            df["month"] = df.date.str[:7]
            totals = (
                df.groupby("month")
                .net.sum()
                .reindex(pd.period_range("2024-01", "2026-12", freq="M").astype(str), fill_value=0)
            )
            if label == "baseline":
                base = totals
            delta = totals - base
            for m in totals.index:
                month.append([cut, bp, label, m, totals[m], delta[m]])
            x = df[df.sequence > 1]
            if label == "pooled":
                low, high = np.quantile(
                    rng.choice(delta.to_numpy(), (10000, 36)).sum(axis=1), [0.025, 0.975]
                )
                print(
                    cut,
                    bp,
                    round(delta.sum(), 2),
                    round(low),
                    round(high),
                    int((delta > 0).sum()),
                    int((delta < 0).sum()),
                    "median extra qty",
                    x.qty.median(),
                )
                print(df.groupby("sequence").net.agg(["size", "sum"]))
            extra.append(
                [
                    cut,
                    bp,
                    label,
                    len(x),
                    x.gross.sum(),
                    x.fee.sum(),
                    x.slip.sum(),
                    x.net.sum(),
                    delta.sum(),
                ]
            )
pd.DataFrame(month, columns="cut bp label month net incremental".split()).to_csv(
    folder / "monthly.csv", index=False, float_format="%.5f"
)
pd.DataFrame(
    extra,
    columns="cut bp label extra_trades extra_gross extra_fees extra_slip extra_net delta_vs_baseline".split(),
).to_csv(folder / "incremental.csv", index=False, float_format="%.5f")
