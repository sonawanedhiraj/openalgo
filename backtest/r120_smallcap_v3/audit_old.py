"""R120 audit of the 1998-2007 trades: data faults inside holdings, and how much money was at work."""

import pandas as pd
import r120 as r
from checks import OLDP, V2, V3

p = pd.read_parquet(
    r.ROOT / "panel.parquet",
    columns=["date", "symbol", "open", "close", "aopen", "aclose", "mult", "inferred_ca"],
)
p = p.sort_values(["symbol", "date"])
p["jump"] = p.aopen / p.groupby("symbol").aclose.shift(1)
p["gapd"] = p.groupby("symbol").date.diff().dt.days
p["raw"] = p.open / p.groupby("symbol").close.shift(1)
r.init("small")
d = r._D["d"]
for nm, v in (("v2", V2), ("v3", V3)):
    x = r.run(d, **(v | OLDP | {"slip": 0.005}))
    print(nm, "invested by year", x["inv"].groupby(x["inv"].index.year).mean().round(2).to_dict())
    t = x["tr"]
    q = p.merge(t, left_on="symbol", right_on="sym")
    q = q[(q.date > q.d_in) & (q.date <= q.d_out)]
    up = q[(q.jump > 1.3)]
    print(
        " trades",
        len(t),
        "| up-jumps >30% while held",
        len(up),
        "| no trading 30+ days while held",
        int((q.gapd > 30).sum()),
        "| inferred splits while held",
        int(q.inferred_ca.sum()),
    )
    print(up[["sym", "date", "jump", "gapd", "ret", "pnl"]].to_string(index=False))
    s = q[q.inferred_ca][["sym", "date", "raw", "mult", "jump", "ret", "pnl"]]
    print(s.sort_values("pnl", ascending=False).head(25).round(3).to_string(index=False))
    print(
        " share of profit from trades holding an inferred split",
        round(t[t.sym.isin(s.sym)].pnl.sum() / t.pnl.sum(), 2),
        "top10 share",
        round(t.pnl.nlargest(10).sum() / t.pnl.sum(), 2),
    )
