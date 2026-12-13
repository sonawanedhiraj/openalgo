# ruff: noqa  -- one-off research script, kept as run
"""Tune the option leg of Red Bar S1/S2 quality trades on 2024-2025, test on 2026.
Signals and exits unchanged (stock price). Varies: strike (OTM1 / ATM / ITM1 / ITM2 put), expiry (near >= D+4 / next),
and records liquidity + market regime so filters can be chosen on 2024-2025 only.
Writes opt_tune_trades.parquet-like CSV: one row per trade x config.  Usage: python3 options_tune.py
"""

import glob
import math

import duckdb
import numpy as np
import pandas as pd

R = 0.065
FO = "../r85_options/data/fo.duckdb"
_erf = np.frompyfunc(math.erf, 1, 1)


def ncdf(x):
    return 0.5 * (1.0 + _erf(np.asarray(x, dtype=float) / math.sqrt(2.0)).astype(float))


def bs_put(S, K, t, v):
    t = np.maximum(t, 1e-6)
    sv = v * np.sqrt(t)
    d1 = (np.log(S / K) + (R + 0.5 * v * v) * t) / sv
    d2 = d1 - sv
    return K * np.exp(-R * t) * ncdf(-d2) - S * ncdf(-d1)


def iv_put(P, S, K, t):
    lo, hi = np.full(len(P), 0.01), np.full(len(P), 5.0)
    for _ in range(50):
        m = (lo + hi) / 2
        up = bs_put(S, K, t, m) > P
        hi = np.where(up, m, hi)
        lo = np.where(up, lo, m)
    v = (lo + hi) / 2
    return np.where((v < 0.02) | (v > 4.9), np.nan, v)


# ---- quality trades, all years (same rule as quality_filter.py)
t = pd.read_csv("sel_trades.csv", parse_dates=["t_in"])
t = t[
    t.setup.isin(["S1a_break_red_k2", "S2a_break_red_k2"])
    & (t.c1_body_pct <= -0.9)
    & (t.mkt_red_share >= 0.5)
]
t = t.sort_values(["setup", "date", "t_in", "c1_body_pct"]).groupby(["setup", "date"]).head(5)
full = []
for sym in t.symbol.unique():
    x = pd.read_csv(f"trades/{sym}.csv", usecols=["symbol", "setup", "date", "t_out", "exit"])
    full.append(x[x.setup.isin(["S1a_break_red_k2", "S2a_break_red_k2"])])
t = t.merge(pd.concat(full), on=["symbol", "setup", "date"], how="left")
feat = pd.concat(
    [
        pd.read_csv(f, usecols=["symbol", "date", "d_close", "below_sma20"])
        for f in glob.glob("features/*.csv")
    ]
)
reg = feat.groupby("date").below_sma20.mean().rename("mkt_below20")
feat = feat.sort_values(["symbol", "date"])
feat["prev_close"] = feat.groupby("symbol").d_close.shift(1)
t = t.merge(
    feat[["symbol", "date", "d_close", "prev_close"]], on=["symbol", "date"], how="left"
).merge(reg, on="date", how="left")
t["d"] = pd.to_datetime(t.date)

# ---- option chain rows needed: PE, symbol, prev and d, expiries within 75 days
c = duckdb.connect()
c.execute(f"ATTACH '{FO}' AS f (READ_ONLY)")
days = (
    c.execute(
        "SELECT DISTINCT date FROM f.fo WHERE kind='OPT' AND date >= DATE '2023-12-01' ORDER BY 1"
    )
    .df()
    .date
)
days = pd.to_datetime(days).values
t["prev"] = pd.to_datetime([days[np.searchsorted(days, np.datetime64(x)) - 1] for x in t.d])
pairs = pd.concat(
    [
        t[["symbol", "prev"]].rename(columns={"prev": "date"}),
        t[["symbol", "d"]].rename(columns={"d": "date"}),
    ]
).drop_duplicates()
c.register("pairs", pairs)
ch = c.execute("""SELECT o.symbol, o.date, o.expiry, o.strike, o.close, o.contracts, o.lot FROM f.fo o
  JOIN pairs p ON o.symbol=p.symbol AND o.date=CAST(p.date AS DATE)
  WHERE o.kind='OPT' AND o.opt='PE' AND o.expiry <= o.date + INTERVAL 75 DAY""").df()
ch["date"] = pd.to_datetime(ch.date)
ch["expiry"] = pd.to_datetime(ch.expiry)
chp = {k: g for k, g in ch.groupby(["symbol", "date"])}
lot_by_sym = ch.dropna(subset=["lot"]).sort_values("date").groupby("symbol").lot.last()

rows = []
for r in t.itertuples():
    P = chp.get((r.symbol, r.prev))
    D = chp.get((r.symbol, r.d))
    if P is None:
        continue
    exps = sorted(e for e in P.expiry.unique() if e >= r.d + pd.Timedelta(days=4))
    for ename, e in (
        ("near", exps[0] if exps else None),
        ("next", exps[1] if len(exps) > 1 else None),
    ):
        if e is None:
            continue
        S = P[(P.expiry == e) & (P.contracts > 0)].sort_values("strike")
        if S.empty:
            continue
        ks = S.strike.values
        ia = int(np.argmin(np.abs(ks - r.entry)))
        for oname, off in (("OTM1", -1), ("ATM", 0), ("ITM1", 1), ("ITM2", 2)):
            j = ia + off
            if j < 0 or j >= len(ks):
                continue
            k = ks[j]
            row = S.iloc[j]
            od = D[(D.expiry == e) & (D.strike == k)] if D is not None else None
            rows.append(
                dict(
                    idx=r.Index,
                    expiry_kind=ename,
                    strike_kind=oname,
                    expiry=e,
                    strike=k,
                    opt_prev=row.close,
                    contracts_prev=row.contracts,
                    lot=row.lot if pd.notna(row.lot) else lot_by_sym.get(r.symbol, np.nan),
                    opt_d=od.close.iloc[0] if od is not None and len(od) else np.nan,
                )
            )
O = pd.DataFrame(rows).merge(t, left_on="idx", right_index=True)
O = O[(O.opt_prev >= 0.5) & O.lot.notna() & O.prev_close.notna() & O.d_close.notna()].reset_index(
    drop=True
)

exp_ts = O.expiry + pd.Timedelta(hours=15, minutes=30)
yrs = lambda ts: (exp_ts - ts).dt.total_seconds().values / (365 * 86400)
t_in, t_out = O.t_in + pd.Timedelta(minutes=1), pd.to_datetime(O.t_out)
K = O.strike.values
O["iv0"] = iv_put(
    O.opt_prev.values, O.prev_close.values, K, yrs(O.prev + pd.Timedelta(hours=15, minutes=30))
)
iv1 = iv_put(
    O.opt_d.fillna(0.01).values, O.d_close.values, K, yrs(O.d + pd.Timedelta(hours=15, minutes=30))
)
O["iv1"] = np.where(O.opt_d.notna() & ~np.isnan(iv1), iv1, O.iv0)
frac = lambda ts: (
    ((ts - ts.dt.normalize()).dt.total_seconds() / 3600 - 9.25).clip(0, 6.25) / 6.25
).values
O["pe"] = bs_put(O.entry.values, K, yrs(t_in), (O.iv0 + (O.iv1 - O.iv0) * frac(t_in)).values)
O["px"] = bs_put(O.exit.values, K, yrs(t_out), (O.iv0 + (O.iv1 - O.iv0) * frac(t_out)).values)
O = O[O.iv0.notna() & (O.pe > 0.5)].copy()
stt = np.where(O.d < "2024-10-01", 0.000625, 0.001)
for s in (0.005, 0.01, 0.02):
    buy, sell = O.pe * (1 + s), O.px * (1 - s)
    fees = buy * 0.0005 + sell * 0.0005 + sell * stt + buy * 0.00003 + 0.18 * (buy + sell) * 0.0005
    O[f"net{int(s * 1000)}"] = (sell - buy - fees) * O.lot - 40 * 1.18
O["gross"] = (O.px - O.pe) * O.lot
O["cost10"] = O.gross - O.net10
O["premium"] = O.pe * O.lot
O["turnover_prev_lakh"] = O.opt_prev * O.lot * O.contracts_prev / 1e5
O["year"] = O.d.dt.year
keep = [
    "symbol",
    "setup",
    "date",
    "year",
    "t_in",
    "t_out",
    "entry",
    "exit",
    "reason",
    "pts",
    "expiry_kind",
    "strike_kind",
    "expiry",
    "strike",
    "lot",
    "opt_prev",
    "opt_d",
    "contracts_prev",
    "turnover_prev_lakh",
    "iv0",
    "iv1",
    "pe",
    "px",
    "premium",
    "gross",
    "cost10",
    "net5",
    "net10",
    "net20",
    "mkt_below20",
    "mkt_red_share",
    "c1_body_pct",
    "risk",
]
O[keep].to_csv("opt_tune_trades.csv", index=False)
print(len(t), "trades ->", len(O), "trade x config rows")
print(
    O.groupby(["setup", "expiry_kind", "strike_kind", O.year < 2026])
    .net10.agg(["count", "mean", "sum"])
    .round(0)
    .to_string()
)
