# ruff: noqa  -- one-off research script, kept as run
"""Red Bar S1/S2 quality trades, 2026, executed with ATM PUT options instead of the stock.
Signals, stop loss, 2R target and 15:20 time exit are unchanged and judged on the STOCK price; the option is only
priced at the entry and exit moments. Pricing follows R88 stage 2b: Black-Scholes, r=6.5%, IV inverted from the REAL
NSE bhavcopy closes of that contract on D-1 (IV0) and D (IV1), linear in session time; constant-IV0 as a check.
Contract (R88 rule): PE, nearest expiry with expiry >= D+4 calendar days, strike nearest the entry price among
contracts traded on D-1. 1 lot. Costs as R88: slippage s/side, exchange 0.05%/side, STT 0.1% on sell premium,
stamp 0.003% buy, GST 18% on exchange charges, brokerage Rs40 + GST.
Usage: python3 options_bt.py   (run inside backtest/redbar_fno)
"""

import glob
import math
import os

import duckdb
import numpy as np
import pandas as pd

_erf = np.frompyfunc(math.erf, 1, 1)


class norm:  # scipy-free normal CDF
    @staticmethod
    def cdf(x):
        return 0.5 * (1.0 + _erf(np.asarray(x, dtype=float) / math.sqrt(2.0)).astype(float))


R = 0.065
FO = "../r85_options/data/fo.duckdb"
LAST_FO_DAY = "2026-11-13"


def bs(S, K, t, v, cp):
    t = np.maximum(t, 1e-6)
    sv = v * np.sqrt(t)
    d1 = (np.log(S / K) + (R + 0.5 * v * v) * t) / sv
    d2 = d1 - sv
    return np.where(
        cp == 1,
        S * norm.cdf(d1) - K * np.exp(-R * t) * norm.cdf(d2),
        K * np.exp(-R * t) * norm.cdf(-d2) - S * norm.cdf(-d1),
    )


def iv(P, S, K, t, cp):
    lo, hi = np.full(len(P), 0.01), np.full(len(P), 5.0)
    for _ in range(60):
        m = (lo + hi) / 2
        up = bs(S, K, t, m, cp) > P
        hi = np.where(up, m, hi)
        lo = np.where(up, lo, m)
    v = (lo + hi) / 2
    return np.where((v < 0.02) | (v > 4.9), np.nan, v)


# 1. the filtered trades, with exit time/price from the full trade files
q = pd.concat(
    [
        pd.read_csv(
            f"quality_trades_2026_{s}.csv",
            usecols=["symbol", "setup", "date", "entry", "sl", "risk", "pts", "R", "reason"],
        ).assign(strat=s)
        for s in ("S1", "S2")
    ],
    ignore_index=True,
)
q = q[q.date <= LAST_FO_DAY]
full = []
for sym in q.symbol.unique():
    t = pd.read_csv(
        f"trades/{sym}.csv", usecols=["symbol", "setup", "date", "t_in", "t_out", "exit"]
    )
    full.append(t[t.setup.isin(q.setup.unique())])
q = q.merge(pd.concat(full), on=["symbol", "setup", "date"], how="left")
# 2. stock closes for D-1 and D (IV anchoring)
feat = pd.concat(
    [pd.read_csv(f, usecols=["symbol", "date", "d_close"]) for f in glob.glob("features/*.csv")]
)
feat = feat.sort_values(["symbol", "date"])
feat["prev_close"] = feat.groupby("symbol").d_close.shift(1)
q = q.merge(feat, on=["symbol", "date"], how="left")

# 3. map to the option contract and its real closes
c = duckdb.connect()
c.execute(f"ATTACH '{FO}' AS f (READ_ONLY)")
c.register("q", q)
m = c.execute("""
WITH days AS (SELECT DISTINCT date FROM f.fo WHERE kind='OPT' AND date >= DATE '2025-12-01'),
qq AS (SELECT q.*, CAST(q.date AS DATE) d, (SELECT max(date) FROM days WHERE date < CAST(q.date AS DATE)) prev FROM q),
o AS (SELECT symbol, date, expiry, strike, close, contracts, lot FROM f.fo
      WHERE kind='OPT' AND opt='PE' AND date >= DATE '2025-12-01' AND symbol IN (SELECT DISTINCT symbol FROM q)),
ex AS (SELECT qq.symbol, qq.setup, qq.d, min(o.expiry) expiry FROM qq JOIN o ON o.symbol=qq.symbol AND o.date=qq.prev
       WHERE o.expiry >= qq.d + INTERVAL 4 DAY GROUP BY 1,2,3),
k AS (SELECT qq.symbol, qq.setup, qq.d, ex.expiry, arg_min(o.strike, abs(o.strike - qq.entry)) strike
      FROM qq JOIN ex USING (symbol, setup, d) JOIN o ON o.symbol=qq.symbol AND o.date=qq.prev AND o.expiry=ex.expiry
      AND o.contracts > 0 GROUP BY 1,2,3,4)
SELECT qq.*, k.expiry, k.strike,
  (SELECT max(close) FROM o WHERE o.symbol=qq.symbol AND o.date=qq.prev AND o.expiry=k.expiry AND o.strike=k.strike) opt_prev,
  (SELECT max(close) FROM o WHERE o.symbol=qq.symbol AND o.date=qq.d AND o.expiry=k.expiry AND o.strike=k.strike) opt_d,
  (SELECT max(contracts) FROM o WHERE o.symbol=qq.symbol AND o.date=qq.d AND o.expiry=k.expiry AND o.strike=k.strike) contracts_d,
  (SELECT max(lot) FROM o WHERE o.symbol=qq.symbol AND o.date=qq.prev AND o.expiry=k.expiry) lot
FROM qq LEFT JOIN k USING (symbol, setup, d)""").df()
n_all = len(m)
T = m[
    m.opt_prev.notna()
    & (m.opt_prev >= 1)
    & m.prev_close.notna()
    & m.d_close.notna()
    & m.lot.notna()
].reset_index(drop=True)

# 4. price entry and exit
d = pd.to_datetime(T.d)
prev = pd.to_datetime(T.prev)
exp_ts = pd.to_datetime(T.expiry) + pd.Timedelta(hours=15, minutes=30)
yrs = lambda ts: (exp_ts - ts).dt.total_seconds().values / (365 * 86400)
t_in, t_out = (
    pd.to_datetime(T.t_in) + pd.Timedelta(minutes=1),
    pd.to_datetime(T.t_out),
)  # t_in is the signal bar
cp, K = np.full(len(T), -1), T.strike.values
T["iv0"] = iv(
    T.opt_prev.values, T.prev_close.values, K, yrs(prev + pd.Timedelta(hours=15, minutes=30)), cp
)
iv1 = iv(
    T.opt_d.fillna(0.01).values,
    T.d_close.values,
    K,
    yrs(d + pd.Timedelta(hours=15, minutes=30)),
    cp,
)
T["iv1"] = np.where(T.opt_d.notna() & ~np.isnan(iv1), iv1, T.iv0)
frac = lambda ts: (
    ((ts - ts.dt.normalize()).dt.total_seconds() / 3600 - 9.25).clip(0, 6.25) / 6.25
).values
for tag, ive, ivx in [
    ("interp", T.iv0 + (T.iv1 - T.iv0) * frac(t_in), T.iv0 + (T.iv1 - T.iv0) * frac(t_out)),
    ("const", T.iv0, T.iv0),
]:
    T[f"pe_{tag}"] = bs(T.entry.values, K, yrs(t_in), ive.values, cp)
    T[f"px_{tag}"] = bs(T.exit.values, K, yrs(t_out), ivx.values, cp)
T = T[T.iv0.notna() & (T.pe_interp > 0.5)].copy()


def costs(pe, px, lot, s):
    buy, sell = pe * (1 + s), px * (1 - s)
    slip = (buy - pe) + (px - sell)
    fees = (
        buy * 0.0005 + sell * 0.0005 + sell * 0.001 + buy * 0.00003 + 0.18 * (buy + sell) * 0.0005
    )
    return (slip + fees) * lot + 40 * 1.18


for tag in ("interp", "const"):
    T[f"gross_rs_{tag}"] = (T[f"px_{tag}"] - T[f"pe_{tag}"]) * T.lot
    for s in (0.005, 0.01, 0.02):
        T[f"cost_rs_{tag}_{int(s * 1000)}"] = costs(T[f"pe_{tag}"], T[f"px_{tag}"], T.lot, s)
        T[f"net_rs_{tag}_{int(s * 1000)}"] = (
            T[f"gross_rs_{tag}"] - T[f"cost_rs_{tag}_{int(s * 1000)}"]
        )
T["premium_rs"] = T.pe_interp * T.lot
T["stock_rs_per_lot"] = T.pts * T.lot  # same trade done in the stock/future, 1 lot, before costs
T.to_csv("options_trades_2026.csv", index=False)

print(f"trades in: {n_all}, priced: {len(T)}  (rest: no traded PE on D-1 / no lot)")
print(
    f"median IV0 {T.iv0.median() * 100:.1f}%  median premium {T.pe_interp.median() / T.entry.median() * 100:.2f}% of spot  "
    f"median premium per lot Rs {T.premium_rs.median():,.0f}  days to expiry median {(exp_ts - pd.to_datetime(T.t_in)).dt.days.median():.0f}"
)
for s in ("S1", "S2"):
    g = T[T.strat == s]
    mo = g.groupby(g.d.astype(str).str[:7]).agg(
        trades=("lot", "size"),
        gross=("gross_rs_interp", "sum"),
        cost=("cost_rs_interp_10", "sum"),
        net=("net_rs_interp_10", "sum"),
        net_slip05=("net_rs_interp_5", "sum"),
        net_slip2=("net_rs_interp_20", "sum"),
        net_constIV=("net_rs_const_10", "sum"),
        stock_gross=("stock_rs_per_lot", "sum"),
    )
    mo.loc["Total"] = mo.sum()
    print(
        f"\n{s}  win(net) {(g.net_rs_interp_10 > 0).mean():.2f}  avg premium/lot {g.premium_rs.mean():,.0f}  "
        f"avg net/trade {g.net_rs_interp_10.mean():,.0f}  return on premium {g.net_rs_interp_10.sum() / g.premium_rs.sum() * 100:.1f}%"
    )
    print(mo.round(0).astype(int).to_string())
    mo.to_csv(f"options_monthly_2026_{s}.csv")
