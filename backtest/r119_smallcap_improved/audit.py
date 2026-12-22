"""R119 audit: start-date dependence, and version 2 trades re-derived from the raw panel."""

import numpy as np
import pandas as pd
import r119 as r
from checks2 import W

r.init("small")
d = r._D["d"]
b = pd.Series(d["bench"], d["dates"])
for s in ("2008-01-01", "2009-04-01", "2010-01-01", "2012-01-01", "2014-01-01", "2016-01-01", "2018-01-01", "2021-01-01", "2023-01-01"):
    x, y = r.st(r.run(d, **W, start=s)["eq"], s), r.st(b, s)
    print(s, "strategy", {k: round(float(v), 3) for k, v in x.items()}, "bench", {k: round(float(v), 3) for k, v in y.items()})
t = pd.read_csv(r.OUT / "trades2.csv", parse_dates=["d_in", "d_out"])
print(t.groupby("why").size().to_dict(), "one-day holds", int((t.days == 0).sum()))
pick = pd.concat([t[t.why == "stop"].sample(25, random_state=5), t[t.why == "stop"].nlargest(15, "ret")]).drop_duplicates()
p = pd.read_parquet(r.ROOT / "panel.parquet", columns=["date", "symbol", "open", "high", "low", "close", "adj", "mult"],
                    filters=[("symbol", "in", list(pick.sym.unique()))])
bad = 0
for q in pick.itertuples():
    g = p[p.symbol == q.sym].sort_values("date").reset_index(drop=True)
    for c in ("open", "high", "low", "close"):
        g[c] = g[c] * g.adj
    i, k = g.index[g.date == q.d_in][0], g.index[g.date == q.d_out][0]
    ok = [g.close[i - 1] > g.high[: i - 1].max() * (1 - 1e-6), abs(g.open[i] / q.entry - 1) < 1e-4, i - 1 >= 750]
    hi = np.maximum(g.close[i:k].cummax().shift(1).fillna(q.entry), q.entry)
    ok.append(not ((g.low[i:k] <= np.maximum(q.entry * 0.9, hi * 0.7) * (1 - 1e-5)) & (g.high[i:k] != g.low[i:k])).any())
    stop = max(q.entry * 0.9, max([q.entry, *g.close[i:k]]) * 0.7)
    ok.append(abs(min(stop, g.open[k]) / q.exit - 1) < 1e-4)
    if not all(ok):
        bad += 1
        print("MISMATCH", q.sym, q.d_in.date(), q.d_out.date(), ok)
print(len(pick), "trades checked,", bad, "mismatches")
h = p[(p.mult != 1)].merge(pick, left_on="symbol", right_on="sym")
print("splits/bonuses inside held winners:")
print(h[(h.date > h.d_in) & (h.date <= h.d_out)][["symbol", "date", "mult"]].drop_duplicates().to_string(index=False))
