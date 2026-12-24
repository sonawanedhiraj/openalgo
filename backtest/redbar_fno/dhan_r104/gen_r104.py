# ruff: noqa  -- one-off research script, kept as run
"""R104 step 1: every 2026 redbar_put signal under the LIVE rules (services/redbar_put_service.py
defaults = redbar_config as deployed), from historify stock 1m bars (read-only).

Rules replayed: first 5m candle 09:15-09:20; day trades if >= 50% of the universe printed a red
first candle and NIFTY is not oversold (prev close <= -3% vs SMA20 or 5-day return <= -3%);
qualifier = red first candle with body <= -0.9%; signal = first closed 5m bar ending <= 14:30 whose
close < c1_low + 0.44 x range; stop = c1 high, target = entry - 2R, stop -> entry after 1R;
flatten 15:14 (price = the 15:13 minute close, i.e. the print at 15:14:00).
ALL signals are written (not capped): the 5-slot budget, the OI skip and the monthly stop need
option data and are applied in price_r104.py exactly as the live scan does (an OI skip spends no slot).

historify is dividend back-adjusted; every rule here is a same-day comparison, so a constant
per-day factor cannot change a decision. Prices are rescaled to the real spot in price_r104.py.
Usage: python gen_r104.py <historify.duckdb> <universe_dir_with_SYM.csv> <out.csv>
"""

import os
import sys
from datetime import time

import duckdb
import pandas as pd

DB, UNIDIR, OUT = sys.argv[1:4]
START, END = "2026-01-01", "2026-12-18"
MIN_BODY, RED_SHARE, POB, RR, BE_R, OVERSOLD = 0.9, 0.5, 0.44, 2.0, 1.0, 3.0
CUTOFF_END = time(14, 30)
FLAT = time(15, 14)
syms = sorted(f[:-4] for f in os.listdir(UNIDIR) if f.endswith(".csv"))
c = duckdb.connect(DB, read_only=True)
lo = int(pd.Timestamp(START).timestamp()) - 19800 - 40 * 86400
hi = int(pd.Timestamp(END).timestamp()) - 19800 + 86400

nf = c.sql(
    f"select timestamp, close from market_data where symbol='NIFTY' and interval='D' and timestamp between {lo - 60 * 86400} and {hi} order by 1"
).df()
nf["d"] = (pd.to_datetime(nf.timestamp, unit="s") + pd.Timedelta("5h30min")).dt.normalize()
nf = nf.drop_duplicates("d").set_index("d").close


def nifty_regime(d):
    cl = nf[nf.index < d].values
    dist = (cl[-1] / cl[-20:].mean() - 1) * 100 if len(cl) >= 20 else None
    ret5 = (cl[-1] / cl[-6] - 1) * 100 if len(cl) >= 6 else None
    over = (dist is not None and dist <= -OVERSOLD) or (ret5 is not None and ret5 <= -OVERSOLD)
    return dist, ret5, bool(over)


c1s, sigs = [], []
for k, sym in enumerate(syms):
    b = c.sql(
        f"select timestamp, open, high, low, close from market_data where symbol='{sym}' and exchange='NSE' and interval='1m' and timestamp between {lo + 40 * 86400} and {hi} order by 1"
    ).df()
    if b.empty:
        continue
    b["ts"] = pd.to_datetime(b.pop("timestamp"), unit="s") + pd.Timedelta("5h30min")
    b = b.drop_duplicates("ts")
    b["d"] = b.ts.dt.normalize()
    b = b[(b.ts.dt.time >= time(9, 15)) & (b.ts.dt.time <= time(15, 29))]
    for d, g in b.groupby("d"):
        g = g.set_index("ts")
        f = g[g.index.time < time(9, 20)]
        if f.empty or f.index[0].time() > time(9, 16):
            continue
        o, h, l, cl = f.open.iloc[0], f.high.max(), f.low.min(), f.close.iloc[-1]
        body = (cl / o - 1) * 100
        c1s.append((d, sym, cl < o))
        if not (cl < o and h > l and body <= -MIN_BODY):
            continue
        level = l + POB * (h - l)
        post = g[g.index.time >= time(9, 20)]
        bk = post.groupby(post.index.floor("5min"))
        hit = None
        for start, x in bk:
            end = start + pd.Timedelta(minutes=5)
            if end.time() > CUTOFF_END:
                break
            if x.close.iloc[-1] < level:
                hit = (x.index[-1], x.close.iloc[-1], end)
                break
        if hit is None:
            continue
        t_in, entry, bar_end = hit
        risk = h - entry
        if risk <= max(0.05, abs(entry) * 2e-5):
            continue
        tgt, sl = entry - RR * risk, h
        px = why = tx = None
        mfe_low = entry
        after = g[g.index > t_in]
        prev_close, prev_ts = entry, t_in
        for ts, x in after.iterrows():
            if ts.time() >= FLAT:
                px, why, tx = prev_close, "time", prev_ts
                break
            if x.high >= sl:
                px, why, tx = sl, ("sl" if sl > entry else "be"), ts
                break
            if x.low <= tgt:
                px, why, tx = tgt, "tgt", ts
                break
            if BE_R and x.low <= entry - BE_R * risk:
                sl = entry
            prev_close, prev_ts = x.close, ts
        if px is None:
            px, why, tx = prev_close, "time", prev_ts
        sigs.append(
            dict(
                date=d.date(),
                symbol=sym,
                c1_open=o,
                c1_high=h,
                c1_low=l,
                c1_close=cl,
                c1_body_pct=body,
                level=level,
                t_in=t_in,
                bar_end=bar_end,
                entry=entry,
                risk=risk,
                stop=h,
                target=tgt,
                t_out=tx,
                exit=px,
                reason=why,
            )
        )
    if k % 20 == 0:
        print(k, sym, len(sigs), flush=True)

C1 = pd.DataFrame(c1s, columns=["d", "symbol", "red"])
share = (
    C1.groupby("d")
    .red.agg(["mean", "size"])
    .rename(columns={"mean": "red_share", "size": "n_univ"})
)
S = pd.DataFrame(sigs)
S["d"] = pd.to_datetime(S.date)
S = S.merge(share, left_on="d", right_index=True, how="left")
reg = {d: nifty_regime(d) for d in S.d.unique()}
S["nifty_dist20"] = S.d.map(lambda d: reg[d][0])
S["nifty_ret5"] = S.d.map(lambda d: reg[d][1])
S["oversold"] = S.d.map(lambda d: reg[d][2])
S["tradeable_day"] = (S.red_share >= RED_SHARE) & ~S.oversold
S = S.sort_values(["date", "bar_end", "c1_body_pct"]).drop(columns="d")
S.to_csv(OUT, index=False)
days = share[(share.index >= START)]
print("days", len(days), "red-share days", int((days.red_share >= RED_SHARE).sum()))
print(
    "signals",
    len(S),
    "on tradeable days",
    int(S.tradeable_day.sum()),
    "days with signals",
    S[S.tradeable_day].date.nunique(),
)
