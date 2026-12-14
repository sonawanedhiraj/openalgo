# ruff: noqa  -- one-off research script, kept as run
"""R96 - market-regime gate for small-cap gap-up trades. usage: r96_regime.py <period> [frozen_rule.json]
Day features (all known by 09:30): n_gap3 (# universe stocks gapping >= 3%), med_gap, tape15 (median first-15m return),
prev1 (median universe return on D-1), r5 (median 5-day return to D-1), above20 (share of universe closing above its 20d SMA on D-1).
Strategy day P&L: stock filter x entry x stop x exit, book capped at CAP new positions/day (earliest entries first), Rs10k risk each.
Search (main only): single-feature thresholds at IS quantiles + 2-feature AND combos; keep rules with >= 15 trade days in IS and in VAL,
positive mean day-R in both; rank by min(day t). With a frozen rule json, evaluates that rule on the given period only."""

import itertools
import json
import sys

import duckdb
import numpy as np
import pandas as pd

P = sys.argv[1]
FROZEN = sys.argv[2] if len(sys.argv) > 2 else None
CAP = 5
dsrc = {
    "main": "SELECT symbol, bar_date d, open, close FROM read_parquet('../r93_kazi_smallcap/data/d1.parquet')",
    "hold": "SELECT symbol, bar_date d, open, close FROM sc.d1",
}[P]
con = duckdb.connect()
if P == "hold":
    con.execute("ATTACH '../r93_kazi_smallcap/data/bars_smallcap_hist.duckdb' AS sc (READ_ONLY)")
d1 = con.sql(dsrc).df()
d1["d"] = pd.to_datetime(d1.d)
d1 = d1.sort_values(["symbol", "d"])
g = d1.groupby("symbol")
d1["pc"] = g.close.shift(1)
d1["gap"] = d1.open / d1.pc - 1
d1["ret"] = d1.close / d1.pc - 1
d1["ret5"] = d1.close / g.close.shift(5) - 1
d1["sma20"] = g.close.transform(lambda s: s.rolling(20).mean())
d1["ab20"] = (d1.close > d1.sma20).astype(float).where(d1.sma20.notna())
day = d1.groupby("d").agg(
    n_gap3=("gap", lambda x: (x >= 0.03).sum()),
    med_gap=("gap", "median"),
    ret=("ret", "median"),
    ret5=("ret5", "median"),
    ab20=("ab20", "mean"),
    n=("gap", "count"),
)
day["prev1"] = day.ret.shift(1)
day["r5"] = day.ret5.shift(1)
day["above20"] = day.ab20.shift(1)
ev = duckdb.sql(f"SELECT * FROM read_parquet('data/events_feat_{P}.parquet')").df()
ev["d"] = pd.to_datetime(ev.d)
ev["k"] = np.arange(len(ev))
day = day.join(ev.groupby("d").tape15.first())
FEATS = ["n_gap3", "med_gap", "tape15", "prev1", "r5", "above20"]
tr = duckdb.sql(
    f"SELECT k, entry, stop, exit, ei, R, R_s20 FROM read_parquet('data/trades_{P}.parquet')"
).df()
tr = tr.merge(ev[["k", "d", "gap", "r15", "vratio"]], on="k")
SF = {
    "gap3": tr.gap >= 0.03,
    "gap5": tr.gap >= 0.05,
    "gap3_r15pos": (tr.gap >= 0.03) & (tr.r15 > 0),
    "r15_5": tr.r15 >= 0.05,
}
tr["cfg"] = tr.entry + "|" + tr.stop + "|" + tr.exit
series = {}
for sfn, m in SF.items():
    t = tr[m.values].sort_values(["cfg", "d", "ei"])
    t = t.groupby(["cfg", "d"]).head(CAP)
    agg = t.groupby(["cfg", "d"]).agg(R=("R", "sum"), R20=("R_s20", "sum"), n=("R", "size"))
    for cfg, a in agg.groupby(level=0):
        series[(sfn, cfg)] = a.droplevel(0)
print("strategy series:", len(series), flush=True)


def evaluate(rule_mask, s):
    x = s.join(rule_mask.rename("on"), how="inner")
    x = x[x.on]
    return x


if FROZEN:
    fr = json.load(open(FROZEN))
    m = pd.Series(True, index=day.index)
    for f, op, thr in fr["rule"]:
        m &= (day[f] >= thr) if op == ">=" else (day[f] <= thr)
    s = series[(fr["sf"], fr["cfg"])]
    x = evaluate(m.fillna(False), s)
    x["m"] = x.index.to_period("M")
    print(
        f"FROZEN {fr} on {P}: rule days {int(m.sum())}, trade days {len(x)}, trades {int(x.n.sum())}, R/day {x.R.mean():.3f}, "
        f"day t {x.R.mean() / x.R.std() * np.sqrt(len(x)):.2f}, total Rs {x.R.sum() * 1e4:,.0f}, @0.2% {x.R20.sum() * 1e4:,.0f}, green days {(x.R > 0).mean() * 100:.0f}%"
    )
    print(
        (
            x.groupby("m")
            .agg(days=("R", "size"), trades=("n", "sum"), net_Rs=("R", "sum"))
            .assign(net_Rs=lambda d: (d.net_Rs * 1e4).round(0))
        ).to_string()
    )
    fam = []
    for (sf, cfg), ss in series.items():
        if sf != fr["sf"] or not cfg.startswith(fr["cfg"].split("|")[0] + "|"):
            continue
        y = evaluate(m.fillna(False), ss)
        if len(y) > 1:
            fam.append(
                (
                    cfg,
                    len(y),
                    y.R.mean(),
                    y.R.mean() / y.R.std() * np.sqrt(len(y)),
                    y.R20.sum() * 1e4,
                )
            )
    fam = pd.DataFrame(fam, columns=["cfg", "days", "R_day", "t", "Rs_at_0.2pct"])
    print(
        f"FAMILY same filter+entry, all stops/exits: {len(fam)} cfgs, positive {(fam.R_day > 0).sum()}, median R/day {fam.R_day.median():.3f}"
    )
    print(fam.sort_values("t", ascending=False).round(3).to_string(index=False))
    sys.exit()
half = pd.Series(np.where(day.index < "2025-12-12", "IS", "VAL"), index=day.index)
isd = day[half == "IS"]
rules = []
for f in FEATS:
    for q in (0.5, 0.6, 0.7, 0.8, 0.9):
        rules.append(((f, ">=", isd[f].quantile(q)),))
    for q in (0.1, 0.2, 0.3, 0.4, 0.5):
        rules.append(((f, "<=", isd[f].quantile(q)),))
singles = list(rules)
for a, b in itertools.combinations(singles, 2):
    if a[0][0] != b[0][0]:
        rules.append(a + b)
print(
    "rules:",
    len(rules),
    " x strategies:",
    len(series),
    "=",
    len(rules) * len(series),
    "tests",
    flush=True,
)
masks = []
for r in rules:
    m = pd.Series(True, index=day.index)
    for f, op, thr in r:
        m &= (day[f] >= thr) if op == ">=" else (day[f] <= thr)
    masks.append(m.fillna(False))
out = []
for key, s in series.items():
    sh = half.reindex(s.index)
    for r, m in zip(rules, masks):
        on = m.reindex(s.index).fillna(False).values
        res = {}
        okr = True
        for h in ("IS", "VAL"):
            x = s.R.values[on & (sh.values == h)]
            if len(x) < 15 or x.mean() <= 0:
                okr = False
                break
            res[h] = (
                len(x),
                x.mean(),
                x.mean() / (x.std(ddof=1) + 1e-9) * np.sqrt(len(x)),
                s.R20.values[on & (sh.values == h)].sum(),
            )
        if okr:
            out.append(
                dict(
                    sf=key[0],
                    cfg=key[1],
                    rule=" & ".join(f"{f}{op}{thr:.4g}" for f, op, thr in r),
                    rule_raw=json.dumps(r),
                    is_days=res["IS"][0],
                    is_R=res["IS"][1],
                    is_t=res["IS"][2],
                    val_days=res["VAL"][0],
                    val_R=res["VAL"][1],
                    val_t=res["VAL"][2],
                    Rs20_total=(res["IS"][3] + res["VAL"][3]) * 1e4,
                )
            )
o = pd.DataFrame(out)
print("passing both halves:", len(o), flush=True)
if len(o):
    o["score"] = o[["is_t", "val_t"]].min(axis=1)
    o = o.sort_values("score", ascending=False)
    o.to_csv("data/regime_main.csv", index=False)
    pd.set_option("display.width", 250)
    pd.set_option("display.max_colwidth", 70)
    print(o.drop(columns="rule_raw").head(30).round(3).to_string(index=False))
    top = o.head(300)
    print(top.cfg.str.split("|").str[0].value_counts().head(5).to_string())
    print(top.rule.str.extract(r"^(\w+)")[0].value_counts().to_string())
print("BACKTEST_FINISHED")
