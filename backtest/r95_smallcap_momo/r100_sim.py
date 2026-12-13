# ruff: noqa  -- one-off research script, kept as run
"""R100 - Rashed Kazi full rule set, one simulation, all filters as columns. usage: r100_sim.py <main|hold> <pc|open>
Event sets: pc = events_<P> (gap>=3% or first-15m close >= +5% vs prev close); open = events_<P>o (09:15 open -> 09:30 close >= 3%).
Per event, three entries (each is an independent trade):
  brk : first break of first-15m high, any time 09:30..14:30; stop = max(first-candle midpoint, entry - 3%)
  ema : first pull back to 15m 9 EMA (last closed bar), any time 09:30..14:30; fill min(EMA, open); stop 1% below that EMA
  gap : only if gap >= 5%: buy 09:30 open; stop = first-candle midpoint
Exit (all): first of stop / resistance target / 15m close below 9 EMA / 15:15.  Filters recorded, applied in eval:
  rr_ok (resistance - entry >= 2 x risk), circ_ok (upper circuit >= resistance), wick_ok (first-candle close in upper half),
  hema200 / sma200 / pclose for both trend versions, vratio (first-15m volume vs 20-day avg first-15m volume)."""

import sys

import duckdb
import numpy as np
import pandas as pd

P, A = sys.argv[1], sys.argv[2]
S = P + ("o" if A == "open" else "")
ev = (
    duckdb.sql(f"SELECT * FROM read_parquet('data/events_{S}.parquet')")
    .df()
    .sort_values(["symbol", "d"])
    .reset_index(drop=True)
)
ev["d"] = pd.to_datetime(ev.d)
th = duckdb.sql("SELECT * FROM read_parquet('data/trend_hourly.parquet')").df()
th["d"] = pd.to_datetime(th.d)
td = duckdb.sql("SELECT * FROM read_parquet('data/trend_daily.parquet')").df()
td["d"] = pd.to_datetime(td.d)
ev = ev.merge(th, on=["symbol", "d"], how="left").merge(
    td[["symbol", "d", "sma200"]], on=["symbol", "d"], how="left"
)
m1 = duckdb.sql(f"SELECT * FROM read_parquet('data/m1_{S}.parquet') ORDER BY symbol, ts").df()
m1["d"] = m1.ts.dt.normalize()
b15 = duckdb.sql(
    f"SELECT * FROM read_parquet('data/b15_{S}.parquet') ORDER BY symbol, cd, bts"
).df()
b15["cd"] = pd.to_datetime(b15.cd)
b15["ema9"] = b15.groupby(["symbol", "cd"]).c.transform(
    lambda s: s.ewm(span=9, adjust=False).mean()
)
daily = duckdb.sql(f"SELECT * FROM read_parquet('data/daily_{S}.parquet') ORDER BY symbol, d").df()
daily["d"] = pd.to_datetime(daily.d)
gd = {s: g for s, g in daily.groupby("symbol")}
gm = {k: g for k, g in m1.groupby(["symbol", "d"])}
gb = {k: g for k, g in b15.groupby(["symbol", "cd"])}
bandsf = {
    "main": "../r93_kazi_smallcap/data/bands.csv",
    "hold": "../r93_kazi_smallcap/data/bands_hold.csv",
}[P]
bd = pd.read_csv(bandsf, dtype=str)
bd = bd[bd.series.isin(["EQ", "BE", "BZ"]) | bd.series.isna()]
bd["b"] = pd.to_numeric(bd.band.str.extract(r"([0-9.]+)")[0], errors="coerce") / 100
bd.loc[bd.band.str.contains("no", case=False, na=False), "b"] = np.inf
bd["date"] = pd.to_datetime(bd.date)
bmap = {s: g.set_index("date").b.sort_index() for s, g in bd.groupby("symbol")}


def band_for(s, d):
    ser = bmap.get(s)
    if ser is None:
        return np.nan
    ser = ser[(ser.index <= d) & (ser.index >= d - pd.Timedelta(days=7))]
    return ser.iloc[-1] if len(ser) else np.nan


def resistance(s, d, above):
    g = gd.get(s)
    if g is None:
        return np.nan
    h = g[g.d < d].high.values[-250:]
    if len(h) < 20:
        return np.nan
    piv = [
        h[i]
        for i in range(5, len(h) - 5)
        if h[i] >= h[i - 5 : i].max() and h[i] >= h[i + 1 : i + 6].max()
    ]
    piv = [p for p in piv if p > above]
    return min(piv) if piv else np.nan


ev["band"] = [band_for(s, d) for s, d in zip(ev.symbol, ev.d)]
ev["res"] = [resistance(s, d, h) for s, d, h in zip(ev.symbol, ev.d, ev.h15)]
ev["circ"] = ev.pc * (1 + ev.band)
ev["wick_ok"] = (ev.c15 - ev.l15) >= 0.5 * (ev.h15 - ev.l15)
N = 375
I930, I1430, I1515 = 15, 315, 360  # stock stays on the radar all day: entries allowed 09:30..14:30
rows = []
for k, e in ev.iterrows():
    g = gm.get((e.symbol, e.d))
    q = gb.get((e.symbol, e.d))
    if g is None or q is None:
        continue
    mins = ((g.ts - g.ts.dt.normalize()).dt.total_seconds() // 60 - 555).astype(int).values
    ok = (mins >= 0) & (mins < N)
    if ok.sum() < 250:
        continue
    o = np.full(N, np.nan)
    h = o.copy()
    l = o.copy()
    c = o.copy()
    o[mins[ok]] = g.open.values[ok]
    h[mins[ok]] = g.high.values[ok]
    l[mins[ok]] = g.low.values[ok]
    c[mins[ok]] = g.close.values[ok]
    c = pd.Series(c).ffill().values
    o = np.where(np.isnan(o), c, o)
    h = np.where(np.isnan(h), c, h)
    l = np.where(np.isnan(l), c, l)
    if np.isnan(o[I930]) or np.isnan(o[I1515]):
        continue
    qd = q[q.bts.dt.normalize() == e.d]
    Lm = np.full(N, np.nan)
    ema_exit = np.full(N, False)
    ema_close = np.full(N, np.nan)
    for row in qd.itertuples():
        st = int((row.bts - e.d).total_seconds() // 60 - 555)
        en = st + 15
        if 0 <= en < N:
            Lm[en : min(en + 15, N)] = row.ema9
        if 0 < en <= N and row.c < row.ema9:
            ema_exit[en - 1] = True
            ema_close[en - 1] = row.c
    mid = (e.h15 + e.l15) / 2
    E = {}
    idx = np.nonzero(h[I930 : I1430 + 1] > e.h15)[0]
    if len(idx):
        i = I930 + idx[0]
        px = max(e.h15, o[i])
        E["brk"] = (i, px, max(mid, px * 0.97))
    pxa = np.minimum(o, Lm)
    touch = (l <= Lm) & ~np.isnan(Lm)
    rr_here = (e.res - pxa) >= 2 * (pxa - Lm * 0.99) if not np.isnan(e.res) else np.zeros(N, bool)
    idx = np.nonzero((touch & rr_here)[I930 : I1430 + 1])[
        0
    ]  # first touch where 2R still fits below resistance
    if not len(idx):
        idx = np.nonzero(touch[I930 : I1430 + 1])[
            0
        ]  # else first touch (will be dropped by rr_ok in eval)
    if len(idx):
        i = I930 + idx[0]
        px = pxa[i]
        E["ema"] = (i, px, Lm[i] * 0.99)
    if e.gap >= 0.05:
        E["gap"] = (I930, o[I930], mid)
    for en_name, (ei, px, stp) in E.items():
        if np.isnan(px) or np.isnan(stp) or stp >= px * 0.996:
            continue
        risk = px - stp
        ls, hs = l[ei:I1515], h[ei:I1515]
        cand = []
        s_ = np.nonzero(ls <= stp)[0]
        cand.append((s_[0] if len(s_) else 10**6, "stop"))
        if not np.isnan(e.res) and e.res > px:
            t_ = np.nonzero(hs[1:] >= e.res)[0]
            cand.append((t_[0] + 1 if len(t_) else 10**6, "tgt"))
        x_ = np.nonzero(ema_exit[ei + 1 : I1515])[0]
        cand.append((x_[0] + 1 if len(x_) else 10**6, "ema"))
        j, why = min(cand, key=lambda z: z[0])
        if j >= I1515 - ei:
            xi, xp, why = I1515, o[I1515], "time"
        else:
            xi = ei + j
            xp = (
                (stp if j == 0 else min(stp, o[xi]))
                if why == "stop"
                else max(e.res, o[xi])
                if why == "tgt"
                else ema_close[xi]
            )
        rows.append((k, en_name, ei, px, stp, xi, xp, why))
    if k % 1000 == 0:
        print(k, len(ev), len(rows), flush=True)
tr = pd.DataFrame(rows, columns=["k", "entry", "ei", "px", "stp", "xi", "xp", "why"])
f = ev.reset_index().rename(columns={"index": "k"})
keep = [
    "k",
    "symbol",
    "d",
    "pc",
    "o15",
    "h15",
    "l15",
    "c15",
    "gap",
    "r15",
    "vratio",
    "wick_ok",
    "res",
    "band",
    "circ",
    "hema200",
    "sma200",
]
if "r15o" in f:
    keep.append("r15o")
tr = tr.merge(f[keep], on="k")
if "r15o" not in tr:
    tr["r15o"] = tr.c15 / tr.o15 - 1
tr["rr_ok"] = (tr.res - tr.px) >= 2 * (tr.px - tr.stp)
tr["circ_ok"] = tr.circ >= tr.res
notional = np.minimum(10_000 / ((tr.px - tr.stp) / tr.px), 1_000_000)
gross = notional * (tr.xp / tr.px - 1)
brk = 2 * np.minimum(20, 0.0003 * notional)
exch = notional * 2 * 0.0000307
sebi = notional * 2 * 1e-6
fixed = brk + exch + sebi + 0.18 * (brk + exch + sebi) + notional * (0.00025 + 0.00003)
tr["R"] = (gross - fixed - notional * 0.002) / 10_000
tr["R_s20"] = (gross - fixed - notional * 0.004) / 10_000
tr["notional"] = notional
duckdb.register("t", tr)
duckdb.sql(f"COPY t TO 'data/r100_trades_{P}_{A}.parquet' (FORMAT parquet)")
print(
    "DONE",
    S,
    "events",
    len(ev),
    "trades",
    len(tr),
    "| band known",
    round(ev.band.notna().mean(), 3),
    "res",
    round(ev.res.notna().mean(), 3),
    "hema200",
    round(ev.hema200.notna().mean(), 3),
    "sma200",
    round(ev.sma200.notna().mean(), 3),
)
