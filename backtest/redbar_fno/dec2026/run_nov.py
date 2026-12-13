# ruff: noqa  -- one-off research script, kept as run
"""Red Bar S1 (improved book) - December 2026 forward test with REAL option prices.
Rules (frozen from the 2024-25 tuning, unchanged):
  first 5m candle (09:15-09:20) red with body <= -0.9%; >= 50% of the F&O universe opened red;
  short signal = first later 5m close below first-candle low + 0.44 x range (entries to 14:30);
  stop = first-candle high, target 2R, stop to breakeven once 1R in favour, flat 15:20 - all judged on the STOCK;
  max 5 signals/day (earliest first); skip day if NIFTY prev close <= -3% vs 20-day SMA or 5-day return <= -3%;
  monthly stop: no new trades once the month's net <= -Rs50,000.
Execution: buy 1 lot of the ITM1 PUT (one strike above the strike nearest the entry), nearest expiry >= D+4.
Option fills from REAL Kite 1m option bars: entry = open of the minute after the signal; exit = close of the exit minute.
Slippage 0.5 / 1 / 2 % per leg on top; exchange 0.05%/side, STT 0.1% sell, stamp 0.003% buy, GST 18%, Rs40 brokerage + GST.
Run from repo root with OpenAlgo logged in:  run_dec.bat"""

import datetime as dt
import io
import json
import os
import sys
import time

import numpy as np
import pandas as pd

sys.path.insert(0, os.getcwd())
from database.auth_db import get_auth_token_broker, get_first_available_api_key
from utils.httpx_client import get_httpx_client

D = "backtest/redbar_fno/dec2026"
LO, HI = (
    dt.date(2026, 11, 20),
    dt.date(2026, 11, 30),
)  # Nov-expiry puts are gone from Kite; from Nov 20 the D+4 rule picks the live 29-Dec series
auth, _ = get_auth_token_broker(get_first_available_api_key())
cli = get_httpx_client()
H = {"X-Kite-Version": "3", "Authorization": f"token {auth}"}
r = cli.get("https://api.kite.trade/user/profile", headers=H)
print("profile", r.status_code, r.text[:80], flush=True)
if r.status_code != 200:
    sys.exit("Kite session not valid - log in to OpenAlgo first")
last = [0.0]


def hist(tok, a, b, iv="minute"):
    for k in range(6):
        w = 0.36 - (time.time() - last[0])
        if w > 0:
            time.sleep(w)
        last[0] = time.time()
        r = cli.get(
            f"https://api.kite.trade/instruments/historical/{tok}/{iv}",
            params={"from": f"{a} 09:00:00", "to": f"{b} 15:35:00"},
            headers=H,
        )
        if r.status_code == 200:
            c = r.json()["data"]["candles"]
            df = pd.DataFrame(
                [x[:6] for x in c], columns=["ts", "open", "high", "low", "close", "volume"]
            )
            df["ts"] = pd.to_datetime(df.ts.str[:19])
            return df.set_index("ts")
        time.sleep(1.5 * (k + 1))
    print("FAIL", tok, r.status_code, r.text[:100], flush=True)
    return None


# ---- instruments
ins = pd.read_csv(io.StringIO(cli.get("https://api.kite.trade/instruments", headers=H).text))
ins.to_csv(f"{D}/instruments_nov.csv", index=False)
syms = sorted(f[:-4] for f in os.listdir("backtest/redbar_fno/trades") if f.endswith(".csv"))
eq = (
    ins[(ins.exchange == "NSE") & (ins.segment == "NSE") & ins.tradingsymbol.isin(syms)]
    .set_index("tradingsymbol")
    .instrument_token
)
pe = ins[(ins.exchange == "NFO") & (ins.instrument_type == "PE") & ins.name.isin(syms)].copy()
pe["expiry"] = pd.to_datetime(pe.expiry)
print(
    "universe",
    len(syms),
    "equity tokens",
    len(eq),
    "put contracts",
    len(pe),
    "expiries",
    sorted(pe.expiry.dt.date.unique())[:4],
    flush=True,
)
# ---- NIFTY daily regime
nd = hist(256265, LO - dt.timedelta(days=60), HI, "day")
nd.index = nd.index.normalize()
reg = pd.DataFrame(
    {
        "dist20": (nd.close / nd.close.rolling(20).mean() - 1) * 100,
        "ret5": nd.close.pct_change(5) * 100,
    }
).shift(1)
reg["oversold"] = (reg.dist20 <= -3) | (reg.ret5 <= -3)
print(reg.loc[str(LO) :].round(2).to_string(), flush=True)
# ---- stock 1m bars
bars = {}
for i, s in enumerate(syms, 1):
    if s not in eq.index:
        continue
    b = hist(int(eq[s]), LO, HI)
    if b is not None and len(b):
        bars[s] = b
    if i % 30 == 0:
        print("stocks", i, len(syms), flush=True)
pd.concat(bars, names=["symbol"]).to_parquet(f"{D}/stock_1m.parquet") if False else pd.concat(
    bars, names=["symbol"]
).reset_index().to_csv(f"{D}/stock_1m_nov.csv.gz", index=False)
# ---- signals
sig, c1s = [], []
for s, b in bars.items():
    b = b[(b.index.time >= dt.time(9, 15)) & (b.index.time < dt.time(15, 30))]
    for d, m in b.groupby(b.index.date):
        if len(m) < 300:
            continue
        m5 = (
            m.resample("5min", origin="start_day", offset="9h15min")
            .agg({"open": "first", "high": "max", "low": "min", "close": "last"})
            .dropna()
        )
        c1 = m5.iloc[0]
        R1 = c1.high - c1.low
        if R1 <= 0:
            continue
        red = c1.close < c1.open
        body = (c1.close / c1.open - 1) * 100
        c1s.append((s, d, red, body))
        if not red:
            continue
        lo = c1.low + 0.44 * R1
        conf = None
        for t5, x in m5.iloc[1:].iterrows():
            if (t5 + pd.Timedelta("5min")).time() > dt.time(14, 30):
                break
            if x.close < lo:
                conf = (t5, x.close)
                break
        if conf is None:
            continue
        t_in = conf[0] + pd.Timedelta("4min")
        entry = conf[1]
        sl = c1.high
        risk = sl - entry
        if risk <= max(0.05, entry * 2e-5):
            continue
        tgt = entry - 2 * risk
        after = m[m.index > t_in]
        px = why = tx = None
        stop = sl
        for ts, x in after.iterrows():
            if ts.time() >= dt.time(15, 20):
                px, why, tx = x.close, "time", ts
                break
            if x.high >= stop:
                px, why, tx = stop, ("sl" if stop > entry else "be"), ts
                break
            if x.low <= tgt:
                px, why, tx = tgt, "tgt", ts
                break
            if x.low <= entry - risk:
                stop = entry
        if px is None:
            px, why, tx = after.close.iloc[-1], "time", after.index[-1]
        sig.append(
            dict(
                symbol=s,
                date=pd.Timestamp(d),
                t_in=t_in,
                entry=entry,
                sl=sl,
                risk=risk,
                body=body,
                exit=px,
                reason=why,
                t_out=tx,
            )
        )
c1s = pd.DataFrame(c1s, columns=["symbol", "date", "red", "body"])
c1s["date"] = pd.to_datetime(c1s.date)
share = c1s.groupby("date").red.mean().rename("mkt_red_share")
S = pd.DataFrame(sig).merge(share, on="date").join(reg, on="date")
print(
    "\nday filter:\n",
    pd.concat([share, reg.oversold], axis=1).loc[str(LO) :].to_string(),
    flush=True,
)
S["passes"] = (S.body <= -0.9) & (S.mkt_red_share >= 0.5)
T = S[S.passes].sort_values(["date", "t_in", "body"]).groupby("date").head(5)
T = T[~T.oversold.fillna(False)].copy()
print(
    f"\nsignals all {len(S)}, quality {int(S.passes.sum())}, after max5/day + oversold skip {len(T)}",
    flush=True,
)
# ---- option leg with real 1m bars
rows = []
for r in T.itertuples():
    c = pe[(pe.name == r.symbol) & (pe.expiry >= r.date + pd.Timedelta(days=4))]
    if c.empty:
        print("no expiry", r.symbol, r.date.date())
        continue
    e = c.expiry.min()
    c = c[c.expiry == e].sort_values("strike")
    ks = c.strike.values
    ia = int(np.argmin(np.abs(ks - r.entry)))
    j = min(ia + 1, len(ks) - 1)
    k = ks[j]
    row = c.iloc[j]
    ob = hist(int(row.instrument_token), r.date.date(), r.date.date())
    if ob is None or ob.empty:
        print("no option bars", row.tradingsymbol)
        continue
    t1 = r.t_in + pd.Timedelta("1min")
    e_bar = ob[ob.index >= t1]
    x_bar = ob[ob.index <= r.t_out]
    if e_bar.empty or x_bar.empty:
        continue
    pin, tin = e_bar.open.iloc[0], e_bar.index[0]
    pout, tout = x_bar.close.iloc[-1], x_bar.index[-1]
    rec = dict(
        symbol=r.symbol,
        date=r.date.date(),
        t_in=r.t_in,
        entry=round(r.entry, 2),
        sl=round(r.sl, 2),
        reason=r.reason,
        t_out=r.t_out,
        stock_exit=round(r.exit, 2),
        option=row.tradingsymbol,
        strike=k,
        expiry=e.date(),
        lot=int(row.lot_size),
        opt_in=pin,
        opt_in_ts=tin,
        opt_out=pout,
        opt_out_ts=tout,
        opt_in_stale_min=(tin - t1).seconds // 60,
    )
    for s_ in (0.005, 0.01, 0.02):
        buy, sell = pin * (1 + s_), pout * (1 - s_)
        fees = (
            buy * 0.0005
            + sell * 0.0005
            + sell * 0.001
            + buy * 0.00003
            + 0.18 * (buy + sell) * 0.0005
        )
        rec[f"net_{s_ * 100:g}pct"] = round((sell - buy - fees) * row.lot_size - 40 * 1.18, 0)
    rec["gross"] = round((pout - pin) * row.lot_size, 0)
    rec["premium"] = round(pin * row.lot_size, 0)
    rows.append(rec)
O = pd.DataFrame(rows).sort_values("t_in")
cum, keep = 0.0, []
for i, r in O.iterrows():  # monthly stop on the 1% column
    keep.append(i)
    cum += r["net_1pct"]
    if cum <= -50000:
        break
O["taken"] = O.index.isin(keep)
O.to_csv(f"{D}/nov2026_trades.csv", index=False)
pd.set_option("display.width", 260)
print(
    O[
        [
            "date",
            "symbol",
            "t_in",
            "entry",
            "sl",
            "reason",
            "stock_exit",
            "option",
            "lot",
            "opt_in",
            "opt_out",
            "gross",
            "net_0.5pct",
            "net_1pct",
            "net_2pct",
            "taken",
        ]
    ].to_string(index=False)
)
Y = O[O.taken]
print("\nDAILY (1 lot/trade):")
print(
    Y.groupby("date")[["gross", "net_0.5pct", "net_1pct", "net_2pct"]]
    .sum()
    .assign(trades=Y.groupby("date").size())
    .to_string()
)
print(
    f"\nNOV 20-30 2026 TOTAL: trades {len(Y)}, win {(Y.net_1pct > 0).mean() * 100:.0f}%, gross {Y.gross.sum():,.0f}, net@0.5% {Y['net_0.5pct'].sum():,.0f}, "
    f"net@1% {Y.net_1pct.sum():,.0f}, net@2% {Y.net_2pct.sum():,.0f}, avg premium {Y.premium.mean():,.0f}"
)
print("NOV_DONE")
