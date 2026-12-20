# ruff: noqa  -- one-off research script, kept as run
import pandas as pd, numpy as np
from hold2123 import prep, P

h = prep("sel_trades.csv", "index_daily.csv")
h = h[h.date >= "2021-01-01"]
o = prep(P + "sel_trades.csv", P + "index_daily.csv")
x = pd.concat([h, o[o.year == 2026]])
D = o[o.year < 2026]


def rep(f, c, lab):
    f = f.assign(net=f.pct - c)
    d = f.groupby("date").net.sum() / 5  # 5 equal slots, % of the 5-slot book per day
    dm = f.groupby("date").net.mean()
    tot = d.sort_values()
    eq = d.sort_index().cumsum()
    m = d.groupby(d.index.str[:7]).sum()
    q = d.groupby(d.index.str[:4]).sum().round(1)
    print(
        f"{lab:12s} c{c:.2f} n{len(f):4d} mean{f.net.mean():6.3f}% med{f.net.median():6.2f}% win{(f.net > 0).mean() * 100:4.0f}% dayT{dm.mean() / dm.std() * len(dm) ** 0.5:5.2f} | ex top3 days mean{f[~f.date.isin(tot.tail(3).index)].net.mean():6.3f} ex top5 days{f[~f.date.isin(tot.tail(5).index)].net.mean():6.3f} | book%/yr {q.to_dict()} DD{(eq - eq.cummax()).min():5.1f}% green {(m > 0).sum()}/{len(m)}"
    )


for nm, s in (("HOLDOUT 21-23+26", x), ("DISCOVERY 24-25", D)):
    print(nm)
    for r in ["ALL", *"ABCDE"]:
        f = s[s[r]].groupby("date").head(5)
        for c in (0.10, 0.20):
            rep(f, c, r)
# excess over the unfiltered book: label shuffle inside each day (does the filter pick, or just the day?)
f = x.groupby("date").filter(lambda g: g.C.any())
rest = f[~f.C].groupby("date").pct.mean()
c = f[f.C].groupby("date").pct.mean()
z = (c - rest).dropna()
print(
    "C minus same-day other signals, holdout: mean %.3f%% t %.2f days %d"
    % (z.mean(), z.mean() / z.std() * len(z) ** 0.5, len(z))
)
e = pd.read_csv("eval2026_flags.csv.gz", low_memory=False)
e = e[e.tradeable_day.astype(str).eq("True")].sort_values("t_in")
e["pct"] = (e.entry - e.exit) / e.entry * 100
e["date"] = e.date.astype(str)
print("2026 with the LIVE exits (breakeven, 15:14):")
e["ALL"] = True
for r in ["ALL", *"ABCDE"]:
    rep(e[e[r].astype(bool)].groupby("date").head(5), 0.10, r)
