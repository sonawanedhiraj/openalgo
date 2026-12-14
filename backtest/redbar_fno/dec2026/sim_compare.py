# ruff: noqa  -- one-off research script, kept as run
"""Red Bar Dec 2026: rerun the SIMULATED option leg (the method used in the 2024-26 backtest) on the same 15 trades
and compare it with the REAL 1m option fills from run_dec.py.
Simulation (options_tune.py method): Black-Scholes put, r=6.5%, IV inverted from the NSE F&O bhavcopy close of the
SAME contract on D-1 (IV0) and D (IV1), linear in session time; underlying = bhavcopy UndrlygPric for D-1/D.
Bhavcopies fetched from the public NSE archive (nsearchives.nseindia.com/content/fo/BhavCopy_NSE_FO_0_0_0_<date>_F_0000.csv.zip)
into dec2026/bhav/ (the R85 store is NOT touched).  Run from repo root: run_compare.bat"""

import datetime as dt
import math
import os
import sys
import time

import httpx
import numpy as np
import pandas as pd

sys.path.insert(0, "backtest/r85_options")
from fetch_bhav import H, parse, urls

D = "backtest/redbar_fno/dec2026"
B = f"{D}/bhav"
os.makedirs(B, exist_ok=True)
frames = []
with httpx.Client(headers=H, timeout=45, follow_redirects=True) as c:
    for d in [x.date() for x in pd.bdate_range("2026-11-24", "2026-12-11")]:
        p = f"{B}/{d:%Y%m%d}.zip"
        if not os.path.exists(p) and not os.path.exists(p + ".none"):
            raw = None
            for u in urls(d):
                for k in range(3):
                    time.sleep(0.6)
                    try:
                        r = c.get(u)
                    except Exception:
                        time.sleep(2 * (k + 1))
                        continue
                    if r.status_code == 200 and r.content[:2] == b"PK":
                        raw = r.content
                    break
                if raw:
                    break
            if raw:
                open(p, "wb").write(raw)
            else:
                open(p + ".none", "w").close()
        if os.path.exists(p):
            f = parse(open(p, "rb").read(), d)
            frames.append(f)
            print(d, len(f), flush=True)
        else:
            print(d, "not published / holiday", flush=True)
fo = pd.concat(frames)
fo = fo[fo.kind == "OPT"]
fo["date"] = pd.to_datetime(fo.date)
fo["expiry"] = pd.to_datetime(fo.expiry)
fo.to_csv(f"{B}/fo_opt_20261124_20261211.csv.gz", index=False)
days = np.sort(fo.date.unique())
R = 0.065
_erf = np.frompyfunc(math.erf, 1, 1)
ncdf = lambda x: 0.5 * (
    1.0 + np.asarray(_erf(np.asarray(x, dtype=float) / math.sqrt(2.0)), dtype=float)
)


def bs_put(S, K, t, v):
    t = np.maximum(t, 1e-6)
    sv = v * np.sqrt(t)
    d1 = (np.log(S / K) + (R + 0.5 * v * v) * t) / sv
    d2 = d1 - sv
    return K * np.exp(-R * t) * ncdf(-d2) - S * ncdf(-d1)


def iv_put(P, S, K, t):
    lo, hi = 0.01, 5.0
    for _ in range(60):
        m = (lo + hi) / 2
        if bs_put(S, K, t, m) > P:
            hi = m
        else:
            lo = m
    v = (lo + hi) / 2
    return np.nan if v < 0.02 or v > 4.9 else v


T = pd.read_csv(
    f"{D}/dec2026_trades.csv",
    parse_dates=["date", "t_in", "t_out", "expiry", "opt_in_ts", "opt_out_ts"],
)
yrs = lambda e, ts: (e + pd.Timedelta(hours=15, minutes=30) - ts).total_seconds() / (365 * 86400)
frac = lambda ts: min(max((ts.hour + ts.minute / 60 - 9.25) / 6.25, 0), 1)
rows = []
for r in T.itertuples():
    prev = pd.Timestamp(days[np.searchsorted(days, np.datetime64(r.date)) - 1])
    q = fo[
        (fo.symbol == r.symbol)
        & (fo.opt == "PE")
        & (fo.expiry == r.expiry)
        & (fo.strike == r.strike)
    ]
    qp, qd = q[q.date == prev], q[q.date == r.date]
    if qp.empty or qd.empty:
        print("missing bhav", r.symbol, r.date.date())
        continue
    p0, s0 = float(qp.close.iloc[0]), float(qp.underlying.iloc[0])
    p1, s1 = float(qd.close.iloc[0]), float(qd.underlying.iloc[0])
    iv0 = iv_put(p0, s0, r.strike, yrs(r.expiry, prev + pd.Timedelta(hours=15, minutes=30)))
    iv1 = iv_put(p1, s1, r.strike, yrs(r.expiry, r.date + pd.Timedelta(hours=15, minutes=30)))
    if np.isnan(iv1):
        iv1 = iv0
    t1 = r.t_in + pd.Timedelta("1min")
    pe = float(bs_put(r.entry, r.strike, yrs(r.expiry, t1), iv0 + (iv1 - iv0) * frac(t1)))
    px = float(
        bs_put(r.stock_exit, r.strike, yrs(r.expiry, r.t_out), iv0 + (iv1 - iv0) * frac(r.t_out))
    )

    def net(pin, pout, s=0.01):
        buy, sell = pin * (1 + s), pout * (1 - s)
        fees = (
            buy * 0.0005
            + sell * 0.0005
            + sell * 0.001
            + buy * 0.00003
            + 0.18 * (buy + sell) * 0.0005
        )
        return (sell - buy - fees) * r.lot - 40 * 1.18

    rows.append(
        dict(
            date=r.date.date(),
            symbol=r.symbol,
            option=r.option,
            lot=r.lot,
            bhav_close_prev=p0,
            bhav_close_d=p1,
            iv0=round(iv0 * 100, 1),
            iv1=round(iv1 * 100, 1),
            sim_in=round(pe, 2),
            real_in=r.opt_in,
            sim_out=round(px, 2),
            real_out=r.opt_out,
            sim_net=round(net(pe, px)),
            real_net=r.net_1pct,
            diff=round(net(pe, px) - r.net_1pct),
        )
    )
C = pd.DataFrame(rows)
C.to_csv(f"{D}/sim_vs_real.csv", index=False)
pd.set_option("display.width", 250)
print(C.to_string(index=False))
print(
    f"\nTOTAL (1% slip/leg): simulated {C.sim_net.sum():,.0f}  real {C.real_net.sum():,.0f}  difference {C['diff'].sum():,.0f}"
)
print(
    f"entry price error (sim-real)/real: median {((C.sim_in - C.real_in) / C.real_in).median() * 100:+.1f}%  "
    f"exit price error median {((C.sim_out - C.real_out) / C.real_out).median() * 100:+.1f}%"
)
print(
    f"same sign (win/loss) {(np.sign(C.sim_net) == np.sign(C.real_net)).mean() * 100:.0f}% of trades; corr {C.sim_net.corr(C.real_net):.2f}"
)
print("COMPARE_DONE")
