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
sys.path.insert(0, str(source.resolve()))
import guard
import study as st

f = pd.read_csv(out / "risk4.csv", parse_dates=["date"])
yr = f.date.dt.year.to_numpy()

cfg = list(st.configs())
z = st.calculate(cfg, 10, 0.025)
np.testing.assert_allclose(z[0, :, 0], st.t.net, atol=0.01, rtol=0)
a = pd.DataFrame(cfg, columns=st.names)
g, v = guard.run(10, 0.025)
i = g.index[(g.cap == 1250000) & (g.risk == 4) & (g["filter"] == "stable") & (g.guard == 0.01)][0]
np.testing.assert_allclose(v[i], f[st.fields], atol=0.001, rtol=0)
print("verified", len(f), i)
n = len(z)
a = pd.concat([a, g.iloc[:, :4]], ignore_index=True)
z = np.concatenate([z, v])
r = st.metrics(z)
m = z[:, :, 0]
rows = []
for y in range(2022, 2027):
    p = m[:, yr < y]
    loss = -np.minimum(p, 0).sum(1)
    worst = -p.min(1)

    def agg(key, fn, y=y):
        return fn([r[key + str(j)] for j in range(2021, y)], axis=0)

    ret = agg("r", np.min)
    dd = agg("d", np.max)
    ok = agg("ok", np.all) & (ret >= 50) & (dd < 20) & (loss < loss[0]) & (worst < worst[0])
    for label, end in [("grid", n), ("extended", len(r))]:
        ids = np.flatnonzero(ok[:end])
        if not len(ids):
            rows.append({"year": y, "family": label, "count": 0})
            continue
        j = ids[np.lexsort((-ret[ids], worst[ids], dd[ids]))[0]]
        rows.append(
            dict(
                year=y,
                family=label,
                count=len(ids),
                id=j,
                train_min=ret[j],
                train_dd=dd[j],
                roi=r[f"r{y}"][j],
                dd=r[f"d{y}"][j],
                valid=r[f"ok{y}"][j],
                left=z[j, yr == y, 2].sum(),
                **a.iloc[j].dropna().to_dict(),
            )
        )
w = pd.DataFrame(rows)
w.to_csv(dest / "walk.csv", index=False)
print(w.iloc[:, :10].round(2).to_string(index=False))
mon = np.add.reduceat(m, np.flatnonzero(~f.date.dt.to_period("M").duplicated()), axis=1)[:, :60]
np.savez(dest / "private.npz", mon=mon, ok=r.fullok.to_numpy(), idx=n + i)
