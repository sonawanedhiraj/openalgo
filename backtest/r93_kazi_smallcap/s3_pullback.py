# ruff: noqa  -- one-off research script, kept as run
"""R94 - Rashed Kazi momentum, PULLBACK-TO-9-EMA entry as shown in his video examples (20:00-27:59):
after a +7-10% first 15m candle, buy when price pulls back to the 15m 9 EMA; stop just below the EMA; target = daily
resistance; exit on a 15m close below the 9 EMA; 15:15 time exit. Upper circuit (actual NSE daily band) must be at or
above the resistance. Pre-registered variants P0..P7, all reported. Same data/costs/sizing as R93."""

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


import os

# ---- NSE price bands (sec_list files) -> circuit = prev_close * (1 + band)
bandmap = {}
if os.path.exists("data/bands.csv"):
    bd = pd.read_csv("data/bands.csv", dtype=str)
    bd = bd[bd.series.isin(["EQ", "BE", "BZ", "SM", "ST"]) | bd.series.isna()]
    bd["b"] = pd.to_numeric(bd.band.str.extract(r"([0-9.]+)")[0], errors="coerce") / 100
    bd.loc[bd.band.str.contains("no", case=False, na=False), "b"] = np.inf
    bd["date"] = pd.to_datetime(bd.date)
    for sy, g in bd.groupby("symbol"):
        bandmap[sy] = (
            g.sort_values("date")[["date", "b"]].drop_duplicates("date").set_index("date").b
        )


def band_for(sy, d):
    ser = bandmap.get(sy)
    if ser is None:
        return np.nan
    ser = ser[(ser.index <= d) & (ser.index >= d - pd.Timedelta(days=7))]
    return ser.iloc[-1] if len(ser) else np.nan


feat["band"] = [band_for(sy, d) for sy, d in zip(feat.symbol, feat.d)]
feat["circuit"] = feat.prev_close * (1 + feat.band)
feat["gap"] = feat.d_open / feat.prev_close - 1


def charges(entry, exitp, qty, slip):
    b, s_ = entry * qty, exitp * qty
    brk = min(20, 0.0003 * b) + min(20, 0.0003 * s_)
    exch = 0.0000307 * (b + s_)
    sebi = 0.000001 * (b + s_)
    return (
        brk
        + exch
        + sebi
        + 0.18 * (brk + exch + sebi)
        + 0.00025 * s_
        + 0.00003 * b
        + slip * (b + s_)
    )


T = pd.Timestamp


def tt(x):
    return T(x).time()


def run_exit(m, eb_idx, entry, stop, tgt, ema_exit):
    after = m.iloc[eb_idx:]
    for j, b in enumerate(after.itertuples()):
        if b.ts.time() >= tt("15:15"):
            return b.open, "time", b.ts
        if b.low <= stop:
            return (min(stop, b.open) if j > 0 else stop), "stop", b.ts
        if j > 0 and b.high >= tgt:
            return max(tgt, b.open), "target", b.ts
        end = b.ts + pd.Timedelta(minutes=1)
        if end in ema_exit and j > 0:
            return ema_exit[end], "ema9", b.ts
    b = after.iloc[-1]
    return b.close, "eod", b.ts


def legs_for(r, v):
    s, d = r.symbol, r.d
    if not (v["lo"] <= r.r15 <= v["hi"]):
        return []
    if r.prev_close < 100 or not (r.adv20 >= 1e5):
        return []
    if v["ema200"] and not (r.c > r.ema200):
        return []
    if v["wick"] and not r.wick_ok:
        return []
    if np.isnan(r.res):
        return []
    if v["circuit"]:
        if np.isnan(r.circuit) or r.circuit < r.res:
            return []
    elif r.res > r.prev_close * 1.20:
        return []
    m = gm1.get((s, d))
    q = g15.get((s, d))
    if m is None or q is None:
        return []
    q = q.sort_values("bts")
    lvl = {row.end: row.ema9 for row in q.itertuples()}  # EMA9 known at each 15m bar close
    ema_exit = {row.end: row.c for row in q.itertuples() if row.c < row.ema9}
    t = m.ts.dt.time
    out = []

    def mk(eidx, entry, stop, tag, risk_mult):
        if not (stop < entry) or (r.res - entry) < v["rr"] * (entry - stop):
            return
        xp, why, xt = run_exit(m, eidx, entry, stop, r.res, ema_exit)
        out.append(
            dict(
                symbol=s,
                d=d,
                r15=r.r15,
                leg=tag,
                entry_t=m.ts.iloc[eidx],
                entry=entry,
                stop=stop,
                target=r.res,
                exit_t=xt,
                exit=xp,
                reason=why,
                gross=(xp / entry - 1) * 100,
                risk_mult=risk_mult,
                band=r.band,
                gap=r.gap,
            )
        )

    if (
        v.get("gap_rule") and r.gap >= 0.05
    ):  # strong gap-up: enter at 09:30, stop = first-candle 50%
        i0 = m.index[t >= tt("09:30")]
        if len(i0):
            mk(i0[0], m.open.iloc[i0[0]], (r.h + r.l) / 2, "gap", 1.0)
        return out
    win = m[(t >= tt("09:30")) & (t <= v["end"])]
    for b in win.itertuples():  # pullback to the EMA9 of the last closed 15m bar
        bucket_end = T.combine(b.ts.date(), tt("09:15")) + pd.Timedelta(
            minutes=15 * ((b.ts - T.combine(b.ts.date(), tt("09:15"))).seconds // 900)
        )
        L = lvl.get(bucket_end)
        if L is None or np.isnan(L):
            continue
        if b.low <= L:
            entry = min(b.open, L)
            stop = L * (1 - v["stop_pct"]) if v["stop"] == "ema" else (r.h + r.l) / 2
            mk(b.Index, entry, stop, "dip", 0.5 if v.get("split") else 1.0)
            break
    if v.get("split"):  # 50% on the first-candle-high breakout (09:30-09:44)
        bo = m[(t >= tt("09:30")) & (t <= tt("09:44")) & (m.high > r.h)]
        if len(bo):
            b = bo.iloc[0]
            i = bo.index[0]
            bucket_end = T.combine(b.ts.date(), tt("09:30"))
            L = lvl.get(bucket_end, np.nan)
            stop = L * (1 - v["stop_pct"]) if v["stop"] == "ema" else (r.h + r.l) / 2
            mk(i, max(r.h, b.open), stop, "breakout", 0.5)
    return out


V = {
    "P0_pullback": dict(
        lo=0.07,
        hi=0.10,
        ema200=True,
        wick=False,
        circuit=True,
        rr=2,
        stop="ema",
        stop_pct=0.01,
        end=tt("11:15"),
    ),
    "P1_rr3": dict(
        lo=0.07,
        hi=0.10,
        ema200=True,
        wick=False,
        circuit=True,
        rr=3,
        stop="ema",
        stop_pct=0.01,
        end=tt("11:15"),
    ),
    "P2_window_1300": dict(
        lo=0.07,
        hi=0.10,
        ema200=True,
        wick=False,
        circuit=True,
        rr=2,
        stop="ema",
        stop_pct=0.01,
        end=tt("13:00"),
    ),
    "P3_stop_mid": dict(
        lo=0.07,
        hi=0.10,
        ema200=True,
        wick=False,
        circuit=True,
        rr=2,
        stop="mid",
        stop_pct=0,
        end=tt("11:15"),
    ),
    "P4_no_circuit_chk": dict(
        lo=0.07,
        hi=0.10,
        ema200=True,
        wick=False,
        circuit=False,
        rr=2,
        stop="ema",
        stop_pct=0.01,
        end=tt("11:15"),
    ),
    "P5_split_50_50": dict(
        lo=0.07,
        hi=0.10,
        ema200=True,
        wick=False,
        circuit=True,
        rr=2,
        stop="ema",
        stop_pct=0.01,
        end=tt("11:15"),
        split=True,
    ),
    "P6_gapup_rule": dict(
        lo=0.07,
        hi=0.10,
        ema200=True,
        wick=False,
        circuit=True,
        rr=2,
        stop="ema",
        stop_pct=0.01,
        end=tt("11:15"),
        gap_rule=True,
    ),
    "P7_r15_ge7": dict(
        lo=0.07,
        hi=9,
        ema200=True,
        wick=False,
        circuit=True,
        rr=2,
        stop="ema",
        stop_pct=0.01,
        end=tt("11:15"),
        gap_rule=True,
    ),
}
CAP, RISK = 1_000_000, 10_000
out = []
print("band coverage on candidates:", round(feat.band.notna().mean() * 100, 1), "%", flush=True)
for name, v in V.items():
    tr = [x for r in feat.itertuples() for x in legs_for(r, v)]
    df = pd.DataFrame(tr)
    if df.empty:
        print(name, "no trades")
        continue
    df["variant"] = name
    df["qty"] = np.floor(
        np.minimum(RISK * df.risk_mult / (df.entry - df.stop), CAP * df.risk_mult / df.entry)
    )
    for slip, tag in ((0.001, ""), (0.002, "_s20")):
        ch = [charges(a, b, q, slip) for a, b, q in zip(df.entry, df.exit, df.qty)]
        df["net_rs" + tag] = (df.exit - df.entry) * df.qty - ch
        df["net_pct" + tag] = df["net_rs" + tag] / (df.entry * df.qty) * 100
    out.append(df)
res = pd.concat(out)
wp(res, "data/trades_pullback.parquet")


def summ(g):
    w = g.net_rs > 0
    mo = g.groupby(g.d.dt.to_period("M")).net_rs.sum() / CAP
    allm = pd.period_range("2024-12", "2026-12", freq="M")
    mo = mo.reindex(allm, fill_value=0)
    pf = g.net_rs[w].sum() / -g.net_rs[~w].sum() if (~w).any() else np.inf
    return pd.Series(
        dict(
            n=len(g),
            days=g.d.nunique(),
            win=w.mean() * 100,
            gross=g.gross.mean(),
            net=g.net_pct.mean(),
            t=g.net_pct.mean() / g.net_pct.std() * np.sqrt(len(g)) if len(g) > 1 else np.nan,
            net_s20=g.net_pct_s20.mean(),
            R=(g.net_rs / (RISK * g.risk_mult)).mean(),
            payoff=(g.net_rs[w].mean() / -g.net_rs[~w].mean())
            if w.any() and (~w).any()
            else np.nan,
            pf=pf,
            rs=g.net_rs.sum(),
            sharpe_m=mo.mean() / mo.std() * np.sqrt(12) if mo.std() > 0 else np.nan,
            green_m=(mo > 0).mean() * 100,
            maxdd=(
                g.sort_values("exit_t").net_rs.cumsum()
                - g.sort_values("exit_t").net_rs.cumsum().cummax()
            ).min(),
        )
    )


pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 30)
print(res.groupby("variant").apply(summ).round(2))
res["half"] = np.where(res.d < "2025-12-12", "H1", "H2")
print(res.groupby(["variant", "half"]).apply(summ)[["n", "win", "net", "t", "pf", "rs"]].round(2))
print(res.groupby(["variant", "reason"]).net_pct.agg(["count", "mean"]).round(2))
print(res.groupby(["variant", "leg"]).net_pct.agg(["count", "mean"]).round(2))
print("BACKTEST_FINISHED", flush=True)
