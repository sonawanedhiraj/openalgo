# ruff: noqa  -- one-off research script, kept as run
"""R95 step 2 - simulate every event x entry x stop x exit once -> data/trades_<period>.parquet (one row each, net R).
usage: r95_sim.py <period>.  Bars are minute-indexed from 09:15 (i=0). Decisions use only information available at the time:
EMA9 = EMA of the last CLOSED 15m bar; VWAP = cumulative typical-price VWAP up to the PREVIOUS minute; first-15m/30m levels after they close.
Fills: breakouts at max(level, bar open); dips at min(level, bar open); stop at min(stop, open) (entry bar: stop if its low <= stop,
conservative); targets at max(target, open) from the bar after entry; stop is checked before target in the same bar.
Costs: 0.10%/side slippage (+0.20% variant), STT 0.025% sell, stamp 0.003% buy, NSE 0.00307%/side, SEBI, GST, Rs20/order cap.
Sizing: Rs10,000 risk, notional capped at Rs10 lakh. R = net rupees / 10,000."""

import sys

import duckdb
import numpy as np
import pandas as pd

P = sys.argv[1]
ev = (
    duckdb.sql(f"SELECT * FROM read_parquet('data/events_{P}.parquet')")
    .df()
    .sort_values(["symbol", "d"])
    .reset_index(drop=True)
)
ev["d"] = pd.to_datetime(ev.d)
m1 = duckdb.sql(f"SELECT * FROM read_parquet('data/m1_{P}.parquet') ORDER BY symbol, ts").df()
m1["d"] = m1.ts.dt.normalize()
b15 = duckdb.sql(
    f"SELECT * FROM read_parquet('data/b15_{P}.parquet') ORDER BY symbol, cd, bts"
).df()
b15["cd"] = pd.to_datetime(b15.cd)
b15["ema9"] = b15.groupby(["symbol", "cd"]).c.transform(
    lambda s: s.ewm(span=9, adjust=False).mean()
)
daily = duckdb.sql(f"SELECT * FROM read_parquet('data/daily_{P}.parquet') ORDER BY symbol, d").df()
daily["d"] = pd.to_datetime(daily.d)
gd = {s: g for s, g in daily.groupby("symbol")}
gm = {k: g for k, g in m1.groupby(["symbol", "d"])}
gb = {k: g for k, g in b15.groupby(["symbol", "cd"])}
# bands -> circuit
bandsf = {
    "main": "../r93_kazi_smallcap/data/bands.csv",
    "hold": "../r93_kazi_smallcap/data/bands_hold.csv",
}[P[:4]]
try:
    bd = pd.read_csv(bandsf, dtype=str)
    bd = bd[bd.series.isin(["EQ", "BE", "BZ"]) | bd.series.isna()]
    bd["b"] = pd.to_numeric(bd.band.str.extract(r"([0-9.]+)")[0], errors="coerce") / 100
    bd.loc[bd.band.str.contains("no", case=False, na=False), "b"] = np.inf
    bd["date"] = pd.to_datetime(bd.date)
    bmap = {s: g.set_index("date").b.sort_index() for s, g in bd.groupby("symbol")}
except FileNotFoundError:
    bmap = {}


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
ev["croom"] = ev.pc * (1 + ev.band) / ev.c15 - 1
ev["rroom"] = ev.res / ev.c15 - 1

N = 375
I930, I945, I1000, I1300, I1515 = 15, 30, 45, 225, 360
ENTRIES = ["open930", "orb15", "orb30", "ema9dip", "vwapdip", "vwapreclaim", "newhigh10"]
STOPS = ["low15", "mid15", "pct1.5", "pct3", "vwap0.5"]
EXITS = ["time", "r2", "r3", "ema9", "trail2", "res"]
rows = []
for k, e in ev.iterrows():
    g = gm.get((e.symbol, e.d))
    q = gb.get((e.symbol, e.d))
    if g is None or q is None:
        continue
    mins = (
        ((g.ts - g.ts.dt.normalize()).dt.total_seconds() // 60 - 555).astype(int).values
    )  # 09:15 -> 0
    ok = (mins >= 0) & (mins < N)
    if ok.sum() < 300:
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
    c = pd.Series(c).ffill().values  # minutes with no trade: flat bar at the last close
    o = np.where(np.isnan(o), c, o)
    h = np.where(np.isnan(h), c, h)
    l = np.where(np.isnan(l), c, l)
    if np.isnan(o[I930]) or np.isnan(o[I1515]):
        continue
    tp = (h + l + c) / 3
    cpv = np.cumsum(tp * v)
    cv = np.cumsum(v)
    vwap = np.where(cv > 0, cpv / np.maximum(cv, 1), np.nan)
    vwap_prev = np.r_[np.nan, vwap[:-1]]
    # EMA9 of last closed 15m bar, per minute; 15m-close-below-EMA exit points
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
    runmax_prev = np.r_[np.nan, np.fmax.accumulate(h)[:-1]]
    # ---- entries: (index, price)
    E = {}
    E["open930"] = (I930, o[I930])

    def first(cond, start, end=I1300):
        idx = np.nonzero(cond[start : end + 1])[0]
        return start + idx[0] if len(idx) else None

    i = first(h > e.h15, I930)
    E["orb15"] = (i, max(e.h15, o[i])) if i is not None else None
    i = first(h > e.h30, I945)
    E["orb30"] = (i, max(e.h30, o[i])) if i is not None else None
    i = first(l <= Lm, I930)
    E["ema9dip"] = (i, min(o[i], Lm[i])) if i is not None else None
    i = first(l <= vwap_prev, I930)
    E["vwapdip"] = (i, min(o[i], vwap_prev[i])) if i is not None else None
    below = np.maximum.accumulate((c < vwap) & (np.arange(N) >= I930))
    i = first((c > vwap) & np.r_[False, below[:-1]], I930)
    E["vwapreclaim"] = (i + 1, o[i + 1]) if i is not None and i + 1 <= I1300 else None
    i = first(h > runmax_prev, I1000)
    E["newhigh10"] = (i, max(runmax_prev[i], o[i])) if i is not None else None
    for en_name, ent in E.items():
        if ent is None or np.isnan(ent[1]):
            continue
        ei, px = ent
        stops = {
            "low15": e.l15,
            "mid15": (e.h15 + e.l15) / 2,
            "pct1.5": px * 0.985,
            "pct3": px * 0.97,
            "vwap0.5": (vwap_prev[ei] * 0.995) if not np.isnan(vwap_prev[ei]) else np.nan,
        }
        for st_name, stp in stops.items():
            if np.isnan(stp) or stp >= px * 0.996:
                continue  # need >= 0.4% risk
            risk = px - stp
            seg = slice(ei, I1515)
            ls, hs = l[seg], h[seg]
            sh = np.nonzero(ls <= stp)[0]
            s_i = sh[0] if len(sh) else 10**6

            def tgt_idx(T):
                th = np.nonzero(hs[1:] >= T)[0]
                return th[0] + 1 if len(th) else 10**6

            def fin(xi, xp, why):
                return dict(
                    k=k, entry=en_name, stop=st_name, exit=why, ei=ei, px=px, stp=stp, xi=xi, xp=xp
                )

            for ex in EXITS:
                cand = [(s_i, "stop")]
                if ex in ("r2", "r3"):
                    cand.append((tgt_idx(px + risk * (2 if ex == "r2" else 3)), "tgt"))
                if ex == "res" and not np.isnan(e.res) and e.res > px:
                    cand.append((tgt_idx(e.res), "tgt"))
                if ex == "ema9":
                    ee = np.nonzero(ema_exit[ei + 1 : I1515])[0]
                    cand.append((ee[0] + 1 if len(ee) else 10**6, "ema"))
                if ex == "trail2":
                    tr = np.maximum(stp, np.fmax.accumulate(hs) * 0.98)
                    trp = np.r_[stp, tr[:-1]]
                    th = np.nonzero(ls <= trp)[0]
                    cand = [(th[0] if len(th) else 10**6, "trail")]
                j, why = min(cand, key=lambda x: x[0])
                if j >= I1515 - ei:
                    xp, why, xi = o[I1515], "time", I1515
                else:
                    xi = ei + j
                    if why == "stop":
                        xp = stp if j == 0 else min(stp, o[xi])
                    elif why == "trail":
                        xp = min(trp[j], o[xi]) if j > 0 else stp
                    elif why == "tgt":
                        xp = max(
                            px + risk * (2 if ex == "r2" else 3) if ex != "res" else e.res, o[xi]
                        )
                    else:
                        xp = ema_close[xi]
                rows.append((k, en_name, st_name, ex, why, ei, px, stp, xi, xp))
    if k % 500 == 0:
        print(k, len(ev), len(rows), flush=True)
tr = pd.DataFrame(
    rows, columns=["k", "entry", "stop", "exit", "why", "ei", "px", "stp", "xi", "xp"]
)
risk_frac = (tr.px - tr.stp) / tr.px
notional = np.minimum(10_000 / risk_frac, 1_000_000)
gross_rs = notional * (tr.xp / tr.px - 1)
brk = 2 * np.minimum(20, 0.0003 * notional)
exch = notional * 2 * 0.0000307
sebi = notional * 2 * 1e-6
fixed = brk + exch + sebi + 0.18 * (brk + exch + sebi) + notional * (0.00025 + 0.00003)
tr["R"] = (gross_rs - fixed - notional * 0.002) / 10_000
tr["R_s20"] = (gross_rs - fixed - notional * 0.004) / 10_000
tr["net_pct"] = tr.R * 10_000 / notional * 100
tr["gross_pct"] = (tr.xp / tr.px - 1) * 100
duckdb.register("t", tr)
duckdb.sql(f"COPY t TO 'data/trades_{P}.parquet' (FORMAT parquet)")
duckdb.register("e", ev)
duckdb.sql(f"COPY e TO 'data/events_feat_{P}.parquet' (FORMAT parquet)")
print("DONE", len(ev), "events", len(tr), "rows", flush=True)
