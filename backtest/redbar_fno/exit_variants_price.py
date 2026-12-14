# ruff: noqa  -- one-off research script, kept as run
"""Price the ITM1 put for each exit variant (exit_variants.csv) and compare 2024-25 vs 2026, with the oversold-market
skip (NIFTY prev close > 3% below its 20-day average, or down > 3% over 5 days) and the Rs 50k monthly stop.
Usage: python3 exit_variants_price.py   (needs opt_tune_trades.csv, exit_variants.csv, index_daily.csv)"""

import math

import numpy as np
import pandas as pd

R = 0.065
_erf = np.frompyfunc(math.erf, 1, 1)
ncdf = lambda x: 0.5 * (1.0 + _erf(np.asarray(x, dtype=float) / math.sqrt(2.0)).astype(float))


def bs_put(S, K, t, v):
    t = np.maximum(t, 1e-6)
    sv = v * np.sqrt(t)
    d1 = (np.log(S / K) + (R + 0.5 * v * v) * t) / sv
    d2 = d1 - sv
    return K * np.exp(-R * t) * ncdf(-d2) - S * ncdf(-d1)


O = pd.read_csv("opt_tune_trades.csv", parse_dates=["t_in", "expiry"])
T = O[
    (O.setup == "S1a_break_red_k2")
    & (O.expiry_kind == "near")
    & (O.strike_kind == "ITM1")
    & (O.date <= "2026-11-13")
]
T = T.drop(columns=["exit", "t_out", "reason", "px", "gross", "cost10", "net5", "net10", "net20"])
E = pd.read_csv("exit_variants.csv", parse_dates=["t_out"])
X = T.merge(E, on=["symbol", "date"])
yrs = (X.expiry + pd.Timedelta(hours=15, minutes=30) - X.t_out).dt.total_seconds().values / (
    365 * 86400
)
frac = (
    ((X.t_out - X.t_out.dt.normalize()).dt.total_seconds() / 3600 - 9.25).clip(0, 6.25) / 6.25
).values
X["px"] = bs_put(X.exit.values, X.strike.values, yrs, (X.iv0 + (X.iv1 - X.iv0) * frac).values)
stt = np.where(X.date < "2024-10-01", 0.000625, 0.001)
for s in (0.01, 0.02):
    buy, sell = X.pe * (1 + s), X.px * (1 - s)
    fees = buy * 0.0005 + sell * 0.0005 + sell * stt + buy * 0.00003 + 0.18 * (buy + sell) * 0.0005
    X[f"net{int(s * 1000)}"] = (sell - buy - fees) * X.lot - 40 * 1.18
X["gross"] = (X.px - X.pe) * X.lot
X["cost10"] = X.gross - X.net10

n = pd.read_csv("index_daily.csv")
n = n[n.symbol == "NIFTY"].set_index("d").sort_index()
sma = n.close.rolling(20).mean()
reg = pd.DataFrame(
    {"dist20": (n.close / sma - 1) * 100, "ret5": n.close.pct_change(5) * 100}
).shift(1)
X = X.join(reg, on="date")
X["oversold"] = (X.dist20 <= -3) | (X.ret5 <= -3)


def mstop(x, lim=50000):
    keep = []
    for _, y in x.sort_values("t_in").groupby(x.date.str[:7]):
        cum = 0.0
        for r in y.itertuples():
            keep.append(r.Index)
            cum += r.net10
            if cum <= -lim:
                break
    return x.loc[keep]


def ev(x, col="net10"):
    mo = x.groupby(x.date.str[:7])[col].sum()
    return f"tot={x[col].sum() / 1e5:+5.2f}L mo+={(mo > 0).sum():2d}/{len(mo):2d} worst={mo.min() / 1e3:+4.0f}k"


for v, x in X.groupby("variant"):
    y = mstop(x[~x.oversold])
    print(
        v.ljust(12),
        "2024-25",
        ev(y[y.year < 2026]),
        "| 2026",
        ev(y[y.year == 2026]),
        "| 2026@2%",
        ev(y[y.year == 2026], "net20"),
    )
X.to_csv("exit_variants_priced.csv", index=False)
