import pandas as pd
from guard import run
from study import calculate, metrics, names, out

cases = [(10, 0.025), (10, 0.02), (10, 0.05), (12, 0.025), (15, 0.025), (15, 0.05)]


def passing(a):
    return (
        a.allok & (a.fullr >= 50) & (a.alld < 20) & (a.allworst < 65275.92) & (a.allloss < 3343968)
    )


def rows(a):
    return list(a.itertuples(index=False, name=None))


a = pd.read_csv(out / "grid.csv")
g = pd.read_csv(out / "guard.csv")
b = pd.read_csv(out / "buffer_grid.csv")
choices = rows(a.loc[passing(a), names])
filters = rows(g.loc[passing(g), ["cap", "risk", "filter", "guard"]])
results = []
for bp, rate in cases:
    x = metrics(calculate(choices, bp, rate)).assign(family="grid", key=[str(c) for c in choices])
    y = run(bp, rate, filters)[0].assign(family="guard", key=[str(c) for c in filters])
    z = b[(b.bp == bp) & (b.rate == rate)].copy()
    z["key"] = [str(c) for c in rows(z[["rule", "cap", "weak"]])]
    z["family"] = "buffer"
    results.append(pd.concat([x, y, z]).assign(bp=bp, rate=rate))
q = pd.concat(results, ignore_index=True)
q["pass"] = passing(q)
q.to_csv(out / "sensitivity.csv", index=False)
print(q.groupby(["bp", "rate"])["pass"].sum())
print(q.groupby(["family", "key"])["pass"].sum().max())
