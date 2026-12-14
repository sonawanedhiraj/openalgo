# ruff: noqa  -- one-off research script, kept as run
"""Option 1: check the SIMULATED option prices of the improved Red Bar book (2024-01 -> 2026-11-13) against the REAL
daily range of the same contract from the NSE F&O bhavcopy (open/high/low/close/volume, raw zips of R85).
Book = be_1R_eod exits, NIFTY-oversold skip, Rs50k monthly stop, ITM1 near put, 1 lot (as exit_variants_price.py).
For each trade: is sim entry < real day LOW (cheaper than any real trade = impossible fill)? is sim exit > real day HIGH?
Then re-price with sim prices clamped into the real [low, high] range (a lower bound on the simulation error).
Run from repo root: 0_run_redbar_range.bat"""

import io
import os
import sys
import zipfile

import numpy as np
import pandas as pd

sys.path.insert(0, "backtest/r85_options")
from fetch_bhav import parse

B = "backtest/redbar_fno"
RAW = "backtest/r85_options/data/raw"
X = pd.read_csv(f"{B}/exit_variants_priced.csv")
X = X[X.variant == "be_1R_eod"]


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


T = mstop(X[~X.oversold]).copy()
T["expiry"] = pd.to_datetime(T.expiry).dt.date
print("trades", len(T), T.date.min(), T.date.max(), flush=True)
need = {d: set(zip(g.symbol, g.expiry, g.strike)) for d, g in T.groupby("date")}
rows = []
for i, (d, keys) in enumerate(sorted(need.items())):
    p = f"{RAW}/{d.replace('-', '')}.zip"
    if not os.path.exists(p):
        continue
    f = parse(open(p, "rb").read(), pd.Timestamp(d).date())
    f = f[(f.kind == "OPT") & (f.opt == "PE")]
    f = f[[(s, e, k) in keys for s, e, k in zip(f.symbol, f.expiry, f.strike.astype(float))]]
    rows.append(
        f.assign(date=d)[
            [
                "date",
                "symbol",
                "expiry",
                "strike",
                "open",
                "high",
                "low",
                "close",
                "contracts",
                "value_lakh",
            ]
        ]
    )
    if i % 100 == 0:
        print(i, len(need), flush=True)
R = pd.concat(rows)
R["strike"] = R.strike.astype(float)
for c in ["open", "high", "low", "close", "contracts", "value_lakh"]:
    R[c] = pd.to_numeric(R[c], errors="coerce")
T = T.merge(R, on=["date", "symbol", "expiry", "strike"], how="left")
T = T[T.high.notna() & (T.high > 0)]
T["in_below_low"] = T.pe < T.low
T["in_above_high"] = T.pe > T.high
T["out_above_high"] = T.px > T.high
T["out_below_low"] = T.px < T.low
rng = (T.high - T.low).replace(0, np.nan)
T["in_pos"] = (T.pe - T.low) / rng
T["out_pos"] = (T.px - T.low) / rng
pe_c, px_c = T.pe.clip(T.low, T.high), T.px.clip(T.low, T.high)
stt = np.where(T.date < "2024-10-01", 0.000625, 0.001)


def net(pin, pout, s):
    buy, sell = pin * (1 + s), pout * (1 - s)
    fees = buy * 0.0005 + sell * 0.0005 + sell * stt + buy * 0.00003 + 0.18 * (buy + sell) * 0.0005
    return (sell - buy - fees) * T.lot - 40 * 1.18


T["net_sim"] = net(T.pe, T.px, 0.01)
T["net_clamped"] = net(pe_c, px_c, 0.01)
T["yr"] = T.date.str[:4]
T.to_csv(f"{B}/range_check_trades.csv", index=False)
pd.set_option("display.width", 220)
g = T.groupby("yr")
S = pd.DataFrame(
    {
        "trades": g.size(),
        "entry<low %": g.in_below_low.mean() * 100,
        "entry>high %": g.in_above_high.mean() * 100,
        "exit>high %": g.out_above_high.mean() * 100,
        "exit<low %": g.out_below_low.mean() * 100,
        "entry pos med": g.in_pos.median(),
        "exit pos med": g.out_pos.median(),
        "net sim Rs": g.net_sim.sum(),
        "net clamped Rs": g.net_clamped.sum(),
    }
)
S.loc["ALL"] = [
    len(T),
    T.in_below_low.mean() * 100,
    T.in_above_high.mean() * 100,
    T.out_above_high.mean() * 100,
    T.out_below_low.mean() * 100,
    T.in_pos.median(),
    T.out_pos.median(),
    T.net_sim.sum(),
    T.net_clamped.sum(),
]
print("\n(pos = where the sim price sits inside the real day range: 0 = day low, 1 = day high)")
print(S.round(2).to_string())
bad = T.in_below_low | T.out_above_high
print(
    f"\ntrades with an impossible sim price (entry below day low or exit above day high): {bad.sum()} of {len(T)} "
    f"= {bad.mean() * 100:.1f}%; their sim P&L {T.net_sim[bad].sum():,.0f} vs clamped {T.net_clamped[bad].sum():,.0f}"
)
print(
    f"liquidity: median contracts traded that day {T.contracts.median():.0f}; trades where contract traded < 20 contracts: {(T.contracts < 20).mean() * 100:.0f}%"
)
print("by entry liquidity (contracts on day):")
T["liq"] = pd.cut(
    T.contracts, [-1, 20, 100, 500, 1e12], labels=["<20", "20-100", "100-500", ">500"]
)
print(
    T.groupby("liq", observed=True)
    .agg(
        n=("net_sim", "size"),
        sim=("net_sim", "sum"),
        clamped=("net_clamped", "sum"),
        bad_pct=("in_below_low", lambda x: (x | T.loc[x.index, "out_above_high"]).mean() * 100),
    )
    .round(0)
    .to_string()
)
m = (
    T.groupby(T.date.str[:7])
    .agg(trades=("net_sim", "size"), sim=("net_sim", "sum"), clamped=("net_clamped", "sum"))
    .round(0)
)
print("\n2026 monthly:")
print(m.loc[m.index >= "2026"].to_string())
print("RANGE_DONE")
