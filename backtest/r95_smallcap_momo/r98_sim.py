# ruff: noqa  -- one-off research script, kept as run
"""R98 step 2 - simulate events_<P>a x entry x stop x exit. Minute index 0 = 09:15. Signal candle sb covers minutes 15*sb..15*sb+14;
earliest decision/entry minute T = 15*(sb+1). Fills as R95: breakouts max(level, open), dips min(level, open), stops min(stop, open),
entry bar stop-checked (conservative), stop before target in the same bar. Costs + 0.10%/side slip (R) / 0.20% (R_s20). Rs10k risk, notional <= Rs10L."""

import sys

import duckdb
import numpy as np
import pandas as pd

P = sys.argv[1]
ev = (
    duckdb.sql(f"SELECT * FROM read_parquet('data/events_{P}a.parquet')")
    .df()
    .sort_values(["symbol", "d"])
    .reset_index(drop=True)
)
ev["d"] = pd.to_datetime(ev.d)
m1 = duckdb.sql(f"SELECT * FROM read_parquet('data/m1_{P}a.parquet') ORDER BY symbol, ts").df()
m1["d"] = m1.ts.dt.normalize()
b15 = duckdb.sql(
    f"SELECT * FROM read_parquet('data/b15_{P}a.parquet') ORDER BY symbol, cd, bts"
).df()
b15["cd"] = pd.to_datetime(b15.cd)
b15["ema9"] = b15.groupby(["symbol", "cd"]).c.transform(
    lambda s: s.ewm(span=9, adjust=False).mean()
)
gm = {k: g for k, g in m1.groupby(["symbol", "d"])}
gb = {k: g for k, g in b15.groupby(["symbol", "cd"])}
N = 375
I1430, I1515 = 315, 360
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
    v = np.zeros(N)
    o[mins[ok]] = g.open.values[ok]
    h[mins[ok]] = g.high.values[ok]
    l[mins[ok]] = g.low.values[ok]
    c[mins[ok]] = g.close.values[ok]
    v[mins[ok]] = g.volume.values[ok]
    c = pd.Series(c).ffill().values
    o = np.where(np.isnan(o), c, o)
    h = np.where(np.isnan(h), c, h)
    l = np.where(np.isnan(l), c, l)
    T = 15 * (int(e.sb) + 1)
    if np.isnan(o[T]) or np.isnan(o[I1515]):
        continue
    tp = (h + l + c) / 3
    cv = np.cumsum(v)
    vwap = np.where(cv > 0, np.cumsum(tp * v) / np.maximum(cv, 1), np.nan)
    vwap_prev = np.r_[np.nan, vwap[:-1]]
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

    def first(cond, start, end):
        idx = np.nonzero(cond[start : end + 1])[0]
        return start + idx[0] if len(idx) else None

    E = {"next": (T, o[T])}
    i = first(h > e.sh, T, min(T + 60, I1430))
    E["brk"] = (i, max(e.sh, o[i])) if i is not None else None
    i = first(l <= vwap_prev, T, I1430)
    E["vwapdip"] = (i, min(o[i], vwap_prev[i])) if i is not None else None
    i = first(l <= Lm, T, I1430)
    E["ema9dip"] = (i, min(o[i], Lm[i])) if i is not None else None
    for en_name, ent in E.items():
        if ent is None or np.isnan(ent[1]):
            continue
        ei, px = ent
        stops = {
            "sigLow": e.sl,
            "sigMid": (e.sh + e.sl) / 2,
            "vwap0.5": vwap_prev[ei] * 0.995 if not np.isnan(vwap_prev[ei]) else np.nan,
        }
        for st_name, stp in stops.items():
            if np.isnan(stp) or stp >= px * 0.996:
                continue
            risk = px - stp
            ls, hs = l[ei:I1515], h[ei:I1515]
            sh_ = np.nonzero(ls <= stp)[0]
            s_i = sh_[0] if len(sh_) else 10**6
            for ex in ("time", "r2", "ema9"):
                cand = [(s_i, "stop")]
                if ex == "r2":
                    th = np.nonzero(hs[1:] >= px + 2 * risk)[0]
                    cand.append((th[0] + 1 if len(th) else 10**6, "tgt"))
                if ex == "ema9":
                    ee = np.nonzero(ema_exit[ei + 1 : I1515])[0]
                    cand.append((ee[0] + 1 if len(ee) else 10**6, "ema"))
                j, why = min(cand, key=lambda x: x[0])
                if j >= I1515 - ei:
                    xi, xp, why = I1515, o[I1515], "time"
                else:
                    xi = ei + j
                    xp = (
                        (stp if j == 0 else min(stp, o[xi]))
                        if why == "stop"
                        else max(px + 2 * risk, o[xi])
                        if why == "tgt"
                        else ema_close[xi]
                    )
                rows.append((k, en_name, st_name, ex, why, ei, px, stp, xi, xp))
    if k % 1000 == 0:
        print(k, len(ev), len(rows), flush=True)
tr = pd.DataFrame(
    rows, columns=["k", "entry", "stop", "exit", "why", "ei", "px", "stp", "xi", "xp"]
)
notional = np.minimum(10_000 / ((tr.px - tr.stp) / tr.px), 1_000_000)
gross = notional * (tr.xp / tr.px - 1)
brk = 2 * np.minimum(20, 0.0003 * notional)
exch = notional * 2 * 0.0000307
sebi = notional * 2 * 1e-6
fixed = brk + exch + sebi + 0.18 * (brk + exch + sebi) + notional * (0.00025 + 0.00003)
tr["R"] = (gross - fixed - notional * 0.002) / 10_000
tr["R_s20"] = (gross - fixed - notional * 0.004) / 10_000
duckdb.register("t", tr)
duckdb.sql(f"COPY t TO 'data/trades_{P}a.parquet' (FORMAT parquet)")
print("DONE", len(ev), "events", len(tr), "rows")
