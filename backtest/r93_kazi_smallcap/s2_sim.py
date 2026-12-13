# ruff: noqa  -- one-off research script, kept as run
"""R93 (small/micro caps, historify data; same rules/variants as R92) - Rashed Kazi 'first 15-min momentum' (Upsurge, 2026-11-25) on F&O stocks' 1m bars. Rules are
pre-registered in the report; variants K0..K6 are all reported (no parameter search).
Fill conventions: buy-stop at the first-candle high (gap-through fills at the bar open); stop/target on 1m H/L
(stop first if both touch in one bar); 9-EMA exit at the 15m bar close; time exit at the 15:15 1m open."""

import glob
import sys

import duckdb
import numpy as np
import pandas as pd


def rp(f):
    return duckdb.sql(f"SELECT * FROM read_parquet('{f}')").df()


def wp(df, f):
    duckdb.register("_w", df)
    duckdb.sql(f"COPY _w TO '{f}' (FORMAT parquet)")
    duckdb.unregister("_w")


pd.options.mode.copy_on_write = True
cand = rp("data/candidates.parquet")
cand["d"] = pd.to_datetime(cand["d"])
syms = set(cand.symbol)
d1 = rp("data/d1.parquet")
d1 = d1[d1.symbol.isin(syms)].sort_values(["symbol", "bar_date"])
d1["bar_date"] = pd.to_datetime(d1["bar_date"])
con = duckdb.connect()
con.execute("SET memory_limit='1200MB'; SET threads=1; SET enable_progress_bar=false")
con.register("cand_df", cand[["symbol", "d"]])
# hourly: 160 calendar days before the candidate day (>=600 hourly bars) -> EMA200 of hourly closes, value at D-1 close
b60 = con.sql("""SELECT c.symbol, c.d cd, b.bts, b.c FROM read_parquet('data/b60.parquet') b JOIN cand_df c
   ON b.symbol = c.symbol AND b.d < c.d::DATE AND b.d >= c.d::DATE - 160 ORDER BY 1, 2, 3""").df()
ema200_s = b60.groupby(["symbol", "cd"]).c.apply(
    lambda s: s.ewm(span=200, adjust=False).mean().iloc[-1] if len(s) >= 200 else np.nan
)
del b60
# 15m: candidate day + 7 calendar days before (EMA9 warm-up), EMA computed per candidate window
b15 = con.sql("""SELECT c.symbol, c.d cd, b.d, b.bts, b.c FROM read_parquet('data/b15.parquet') b JOIN cand_df c
   ON b.symbol = c.symbol AND b.d <= c.d::DATE AND b.d >= c.d::DATE - 7 ORDER BY 1, 2, 4""").df()
b15["ema9"] = b15.groupby(["symbol", "cd"]).c.transform(
    lambda s: s.ewm(span=9, adjust=False).mean()
)
b15 = b15[b15.d == b15.cd.dt.date if hasattr(b15.cd, "dt") else b15.d == b15.cd]
b15["d"] = pd.to_datetime(b15["d"])
b15["end"] = b15.bts + pd.Timedelta(minutes=15)
m1 = rp("data/m1_day.parquet").sort_values(["symbol", "ts"])
m1["d"] = m1.ts.dt.normalize()
g15 = {s: g for s, g in b15.groupby(["symbol", "d"])}
gd1 = {s: g.reset_index(drop=True) for s, g in d1.groupby("symbol")}
gm1 = {k: g.reset_index(drop=True) for k, g in m1.groupby(["symbol", "d"])}


def features(r):
    s, d = r.symbol, r.d
    dd = gd1[s]
    past = dd[dd.bar_date < d]
    adv20 = past.volume.tail(20).mean() if len(past) >= 20 else np.nan
    h = past.high.values[-250:]
    res = np.nan
    if len(h) >= 20:
        piv = [
            h[i]
            for i in range(5, len(h) - 5)
            if h[i] >= h[i - 5 : i].max() and h[i] >= h[i + 1 : i + 6].max()
        ]
        above = [p for p in piv if p > r.h]
        if above:
            res = min(above)
    ema200 = ema200_s.get((s, d), np.nan)
    return pd.Series(
        dict(adv20=adv20, res=res, ema200=ema200, wick_ok=(r.c - r.l) >= 0.5 * (r.h - r.l))
    )


feat = cand.join(cand.apply(features, axis=1))


def cost_pct(entry, exitp, slip):
    buy, sell = entry, exitp
    brk = min(20, 0.0003 * buy) + min(20, 0.0003 * sell)
    exch = 0.0000307 * (buy + sell)
    sebi = 0.000001 * (buy + sell)
    taxes = 0.00025 * sell + 0.00003 * buy + 0.18 * (exch + sebi)
    return slip * 2 * 100, None  # placeholder, rupee charges computed on notional below


def simulate(r, v):
    """v: variant dict. Returns trade dict or None."""
    s, d = r.symbol, r.d
    if not (v["lo"] <= r.r15 <= v["hi"]):
        return None
    if r.prev_close < 100 or not (r.adv20 >= 1e5):
        return None
    if v["ema"] and not (r.c > r.ema200):
        return None
    if v["wick"] and not r.wick_ok:
        return None
    m = gm1.get((s, d))
    if m is None:
        return None
    t = m.ts.dt.time
    win = m[(t >= pd.Timestamp("09:30").time()) & (t <= v["entry_end"])]
    if v["trigger"]:
        hit = win[win.high > r.h]
        if hit.empty:
            return None
        eb = hit.iloc[0]
        entry = max(r.h, eb.open)
    else:
        eb = win.iloc[0]
        entry = eb.open
    stop = max((r.h + r.l) / 2, entry * (1 - v["max_stop"])) if v["max_stop"] else (r.h + r.l) / 2
    if stop >= entry:
        return None
    tgt = np.nan
    if v["res"]:
        if np.isnan(r.res) or r.res > r.prev_close * 1.20:
            return None
        tgt = r.res
        if tgt <= entry or (tgt - entry) < v["rr"] * (entry - stop):
            return None
    q = g15.get((s, d))
    ema_exit = {}
    if v["ema9"] and q is not None:
        for _, b in q.iterrows():
            if b.c < b.ema9:
                ema_exit[b.end] = b.c
    after = m[m.ts >= eb.ts]
    exitp = None
    reason = None
    xt = None
    for _, b in after.iterrows():
        if b.ts.time() >= pd.Timestamp("15:15").time():
            exitp, reason, xt = b.open, "time", b.ts
            break
        first = b.ts == eb.ts
        if (b.low <= stop and not first) or (first and b.close <= stop):
            exitp, reason, xt = (min(stop, b.open) if not first else stop), "stop", b.ts
            break
        if not np.isnan(tgt) and b.high >= tgt and not first:
            exitp, reason, xt = max(tgt, b.open), "target", b.ts
            break
        end = b.ts + pd.Timedelta(minutes=1)
        if end in ema_exit and end > eb.ts + pd.Timedelta(minutes=1):
            exitp, reason, xt = b.close, "ema9", b.ts
            break
    if exitp is None:
        exitp, reason, xt = after.iloc[-1].close, "eod", after.iloc[-1].ts
    return dict(
        symbol=s,
        d=d,
        r15=r.r15,
        entry_t=eb.ts,
        entry=entry,
        stop=stop,
        target=tgt,
        exit_t=xt,
        exit=exitp,
        reason=reason,
        gross=(exitp / entry - 1) * 100,
        risk_pct=(1 - stop / entry) * 100,
    )


def charges(entry, exitp, qty, slip):
    b, s = entry * qty, exitp * qty
    brk = min(20, 0.0003 * b) + min(20, 0.0003 * s)
    exch = 0.0000307 * (b + s)
    sebi = 0.000001 * (b + s)
    return (
        brk + exch + sebi + 0.18 * (brk + exch + sebi) + 0.00025 * s + 0.00003 * b + slip * (b + s)
    )


T = pd.Timestamp
V = {
    "K0_faithful": dict(
        lo=0.07,
        hi=0.10,
        ema=True,
        wick=True,
        trigger=True,
        entry_end=T("09:44").time(),
        res=True,
        rr=2,
        max_stop=0.03,
        ema9=True,
    ),
    "K1_no_res_target": dict(
        lo=0.07,
        hi=0.10,
        ema=True,
        wick=True,
        trigger=True,
        entry_end=T("09:44").time(),
        res=False,
        rr=0,
        max_stop=0.03,
        ema9=True,
    ),
    "K2_r15_ge7": dict(
        lo=0.07,
        hi=9,
        ema=True,
        wick=True,
        trigger=True,
        entry_end=T("09:44").time(),
        res=False,
        rr=0,
        max_stop=0.03,
        ema9=True,
    ),
    "K3_entry_to1015": dict(
        lo=0.07,
        hi=0.10,
        ema=True,
        wick=True,
        trigger=True,
        entry_end=T("10:14").time(),
        res=False,
        rr=0,
        max_stop=0.03,
        ema9=True,
    ),
    "K4_minimal": dict(
        lo=0.07,
        hi=0.10,
        ema=False,
        wick=False,
        trigger=True,
        entry_end=T("09:44").time(),
        res=False,
        rr=0,
        max_stop=0,
        ema9=True,
    ),
    "K5_band5_7": dict(
        lo=0.05,
        hi=0.0699999,
        ema=True,
        wick=True,
        trigger=True,
        entry_end=T("09:44").time(),
        res=False,
        rr=0,
        max_stop=0.03,
        ema9=True,
    ),
    "K6_no_trigger": dict(
        lo=0.07,
        hi=0.10,
        ema=True,
        wick=True,
        trigger=False,
        entry_end=T("09:44").time(),
        res=False,
        rr=0,
        max_stop=0.03,
        ema9=True,
    ),
}
CAP, RISK = 1_000_000, 10_000
out = []
for name, v in V.items():
    tr = [x for x in (simulate(r, v) for r in feat.itertuples()) if x]
    df = pd.DataFrame(tr)
    if df.empty:
        print(name, "no trades")
        continue
    df["variant"] = name
    df["qty"] = np.floor(np.minimum(RISK / (df.entry - df.stop), CAP / df.entry))
    for slip, tag in ((0.001, ""), (0.002, "_s20")):
        ch = [charges(a, b, q, slip) for a, b, q in zip(df.entry, df.exit, df.qty)]
        df["net_rs" + tag] = (df.exit - df.entry) * df.qty - ch
        df["net_pct" + tag] = df["net_rs" + tag] / (df.entry * df.qty) * 100
    out.append(df)
res = pd.concat(out)
wp(res, "data/trades.parquet")
wp(feat, "data/features.parquet")


def summ(g):
    w = g.net_rs > 0
    mo = g.groupby(g.d.dt.to_period("M")).net_rs.sum() / CAP
    allm = pd.period_range(g.d.min().to_period("M"), g.d.max().to_period("M"), freq="M")
    mo = mo.reindex(allm, fill_value=0)
    pf = g.net_rs[w].sum() / -g.net_rs[~w].sum() if (~w).any() else np.inf
    return pd.Series(
        dict(
            n=len(g),
            win=w.mean() * 100,
            gross=g.gross.mean(),
            net=g.net_pct.mean(),
            t=g.net_pct.mean() / g.net_pct.std() * np.sqrt(len(g)) if len(g) > 1 else np.nan,
            net_s20=g.net_pct_s20.mean(),
            payoff=(g.net_rs[w].mean() / -g.net_rs[~w].mean())
            if w.any() and (~w).any()
            else np.nan,
            pf=pf,
            rs=g.net_rs.sum(),
            sharpe_m=mo.mean() / mo.std() * np.sqrt(12) if mo.std() > 0 else np.nan,
            green_m=(mo > 0).mean() * 100,
        )
    )


pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 30)
print(res.groupby("variant").apply(summ).round(2))
res["era"] = np.where(res.d < "2025-12-12", "H1_2024-12_to_2025-12", "H2_2025-12_to_2026-12")
fno = set(
    duckdb.sql(
        "SELECT DISTINCT symbol FROM read_parquet('../r92_kazi_open15/data/d1.parquet') WHERE bar_date >= '2025-04-01'"
    )
    .df()
    .symbol
)
res["fno"] = res.symbol.isin(fno)
res["near_circuit"] = res.entry / res.symbol.map(lambda x: 1) >= 0  # placeholder, replaced below
pcm = feat.set_index(["symbol", "d"]).prev_close
res["entry_vs_pc"] = [e / pcm[(sy, dd)] - 1 for e, sy, dd in zip(res.entry, res.symbol, res.d)]
res["near_circuit"] = res.entry_vs_pc >= 0.095
wp(res, "data/trades_tagged.parquet")
print(res.groupby(["variant", "fno"]).apply(summ)[["n", "win", "net", "t", "rs"]].round(2))
print(res.groupby(["variant", "near_circuit"]).apply(summ)[["n", "win", "net", "t"]].round(2))
print(
    res.groupby(["variant", "era"])
    .apply(summ)[["n", "win", "gross", "net", "t", "pf", "rs"]]
    .round(2)
)
print(
    res.groupby(["variant", res.d.dt.year])
    .apply(summ)[["n", "win", "net", "rs"]]
    .round(2)
    .unstack(0)["net"]
)
print(res.groupby(["variant", "reason"]).net_pct.agg(["count", "mean"]).round(2))
