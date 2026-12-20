# ruff: noqa  -- one-off research script, kept as run
"""R105 variant (no historify; spot factor from the signal/flatten minutes) of R104 step 3: replay the LIVE redbar_put entry/exit loop on 2026 with REAL Dhan option bars (#802).

Per tradeable day, signals in the live scan order (signal-bar end, then the stronger red first candle):
  * monthly stop (REAL net <= -Rs50k in the month) -> skip; 5 slots spent -> skip ``max_trades``.
  * contract = the live ``pick_itm_put``: expiry = nearest monthly >= D+4 (#669 roll = Dhan code 2),
    ATM = the strike (NSE bhavcopy chain for that expiry) nearest the REAL spot at the signal, then one
    strike up (itm_steps 1). Real spot = historify price x the day's Dhan-spot/historify ratio (historify
    is dividend back-adjusted; the ratio's median ignores Dhan's rare bad spot prints).
  * OI < 500 lots at the signal minute (Dhan OI, else the D-1 bhavcopy OI) -> skip
    ``oi_below_broker_min``; like live, this spends NO slot, so a later signal can take it.
  * otherwise the trade is TAKEN (a slot is spent) whether or not Dhan can price it.

Pricing (closes only; never on a traded=false minute):
  entry  = close of the first traded minute at/after the signal-bar end (the order goes at +20 s).
           Waits up to ENTRY_CAP min ("entry_ok"); a later traded minute before the exit is used and
           labelled ``entry_late``. No row for the strike at the entry = ``out_of_band_entry`` (Dhan
           serves stock options at ATM+-3 only); no trade at all before the exit = ``no_trade_before_exit``.
  exit   = close of the first traded minute at/after the stock exit minute (time exits: 15:14) up to 15:29.
           No later trade but the strike still in the band -> the contract's NSE bhavcopy close for D
           (``exit_bhav``, floored at intrinsic). The strike left the band (deep ITM) ->
           ``exit_beyond_band``: intrinsic on the real spot, raised to the bhavcopy close on 15:14 exits.
Costs = R101's formula (slippage s per leg + brokerage/STT/exchange/GST/stamp, Rs40 x 1.18).
BS = R101's Black-Scholes method on the SAME contract (IV from the bhavcopy close of D-1 and D, real spot).

    uv run python price_r104.py <signals.csv> <opt_bhav_2026.parquet> <historify.duckdb> <out_dir>
"""

import math
import os
import sys
from datetime import date, timedelta

import duckdb
import numpy as np
import pandas as pd
from dotenv import load_dotenv

load_dotenv()
from database import options_history_db as ohdb

sys.path.insert(0, "C:/workspace/ai-trade-agent/wt-802/backtest/redbar_fno/dhan_r104")
from fetch_r104 import code_for  # noqa: E402

ENTRY_CAP = 15  # minutes
MAX_TRADES, MIN_OI_LOTS, MONTH_STOP = 5, 500, 50_000
PRESCREEN_LOTS = 300  # D-1 bhavcopy OI below this -> skipped without fetching Dhan
CAPITAL = 500_000
R = 0.065
_erf = np.frompyfunc(math.erf, 1, 1)


def ncdf(x):
    return 0.5 * (1.0 + np.asarray(_erf(np.asarray(x, dtype=float) / math.sqrt(2.0)), dtype=float))


def bs_put(S, K, t, v):
    t = np.maximum(t, 1e-6)
    sv = v * np.sqrt(t)
    d1 = (np.log(S / K) + (R + 0.5 * v * v) * t) / sv
    return K * np.exp(-R * t) * ncdf(-(d1 - sv)) - S * ncdf(-d1)


def iv_put(P, S, K, t):
    lo, hi = 0.01, 5.0
    for _ in range(50):
        m = (lo + hi) / 2
        if bs_put(S, K, t, m) > P:
            hi = m
        else:
            lo = m
    v = (lo + hi) / 2
    return np.nan if (v < 0.02 or v > 4.9) else v


def costs(pe, px, lot, d, s):
    stt = 0.001 if str(d) < "2026-04-01" else 0.0015
    tx = 0.0003503 if str(d) < "2026-04-01" else 0.0003553
    buy, sell = pe * (1 + s), px * (1 - s)
    fees = (buy + sell) * (tx + 1e-6) * 1.18 + sell * stt + buy * 0.00003
    return (sell - buy - fees) * lot - 40 * 1.18


SIG, BHAVP, HIST, OUT = sys.argv[1:5]
S = pd.read_csv(SIG, parse_dates=["t_in", "bar_end", "t_out"])
S = S[S.tradeable_day].sort_values(["date", "bar_end", "c1_body_pct"]).reset_index(drop=True)
B = pd.read_parquet(BHAVP)
B = B[(B.opt == "PE") & B.symbol.isin(S.symbol.unique())]
B["date"] = B.date.dt.strftime("%Y-%m-%d")
BH = {k: g for k, g in B.groupby(["symbol", "date"])}
bdays = sorted(B.date.unique())
with ohdb.get_connection() as c:
    FL = c.execute(
        "SELECT underlying, expiry_code, from_date, status FROM options_fetch_log WHERE option_type='PE'"
    ).df()
FL["from_date"] = pd.to_datetime(FL.from_date).dt.strftime("%Y-%m-%d")
fetched = FL.groupby(["underlying", "expiry_code", "from_date"]).status.agg(
    lambda s: "ok" if (s == "ok").any() else "empty"
)
from services.options_history_backfill import ensure_underlyings  # noqa: E402

UNDERS = ensure_underlyings(sorted(S.symbol.unique()))


HP = {}
for _r in S.itertuples():
    _h = {_r.t_in: _r.entry}
    if _r.reason == "time":
        _h[_r.t_out] = _r.exit
    HP[(_r.symbol, str(_r.date))] = pd.Series(_h).sort_index()


def hist_day(sym, d):
    return HP.get((sym, str(d)), pd.Series(dtype=float))


def dhan_day(sym, code, d):
    day = pd.Timestamp(d)
    with ohdb.get_connection() as c:
        x = c.execute(
            """SELECT ts, strike_offset, strike, close, volume, oi, spot FROM options_ohlcv
               WHERE underlying=? AND expiry_flag='MONTH' AND expiry_code=? AND option_type='PE'
                 AND interval='1' AND ts >= ? AND ts < ?""",
            [
                sym,
                int(code),
                day + timedelta(hours=9, minutes=15),
                day + timedelta(hours=15, minutes=31),
            ],
        ).df()
    x["ts"] = pd.to_datetime(x.ts)
    return x


def yrs(exp, ts):
    return max(
        (pd.Timestamp(exp) + pd.Timedelta(hours=15, minutes=30) - ts).total_seconds(), 60
    ) / (365 * 86400)


def frac(ts):
    return min(max((ts.hour + ts.minute / 60 - 9.25) / 6.25, 0), 1)


def evaluate(r):
    """Contract, OI and real/BS prices of one signal. Returns a dict (no slot logic)."""
    d = str(r.date)
    code, exp = code_for(date.fromisoformat(d))
    o = dict(
        code=code,
        expiry=str(exp),
        status=None,
        fallback="",
        K=np.nan,
        lot=np.nan,
        oi_lots=np.nan,
        oi_src="",
        spot_in=np.nan,
        spot_out=np.nan,
        f_adj=np.nan,
        pe_real=np.nan,
        px_real=np.nan,
        in_ts=None,
        out_ts=None,
        in_wait=np.nan,
        pe_bs=np.nan,
        px_bs=np.nan,
        bhav_close=np.nan,
    )
    if r.symbol not in UNDERS:
        o["status"] = "no_dhan_security_id"
    fs = fetched.get((r.symbol, code, d))
    need = o["status"] is None and fs is None
    D = dhan_day(r.symbol, code, d) if fs == "ok" else pd.DataFrame()
    H = hist_day(r.symbol, d)
    sp = D.groupby("ts").spot.median() if len(D) else pd.Series(dtype=float)
    j = pd.concat([sp.rename("s"), H.rename("h")], axis=1).dropna()
    f = float((j.s / j.h).median()) if len(j) >= 1 else np.nan
    ch = BH.get((r.symbol, d))
    chx = ch[ch.expiry == pd.Timestamp(exp)] if ch is not None else None
    if np.isnan(f) and chx is not None and chx.underlying.notna().any() and len(H):
        f = 1.0  # R106: the closing-price / signal-price ratio is the day's MOVE, not an adjustment
        o["fallback"] += "f_bhav;"
    if np.isnan(f):
        f = 1.0
        o["fallback"] += "f_unadjusted;"
    o["f_adj"] = f
    o["spot_in"], o["spot_out"] = r.entry * f, r.exit * f
    if ch is None:
        o["status"] = "not_in_fno"  # no stock option listed on D: live never watches it (#647)
        return o, False
    if chx.empty:
        o["status"] = o["status"] or "no_contract_for_expiry"
        return o, need
    ks = np.sort(chx.strike.unique())
    ia = int(np.argmin(np.abs(ks - o["spot_in"])))
    K = float(ks[min(ia + 1, len(ks) - 1)])
    row = chx[chx.strike == K].iloc[0]
    lot = float(row.lot)
    o.update(K=K, lot=lot, bhav_close=float(row.close))
    # BS on the same contract (R101 method, real spot)
    di = bdays.index(d) if d in bdays else None
    prev = BH.get((r.symbol, bdays[di - 1])) if di else None
    p0 = prev[(prev.expiry == pd.Timestamp(exp)) & (prev.strike == K)] if prev is not None else None
    hd = H[H.index.time <= pd.Timestamp("15:29").time()]
    if False:  # no BS leg in R105
        Hp = hist_day(r.symbol, bdays[di - 1])
        if len(Hp):
            t_prev = pd.Timestamp(bdays[di - 1]) + pd.Timedelta(hours=15, minutes=30)
            iv0 = iv_put(float(p0.close.iloc[0]), float(Hp.iloc[-1]) * f, K, yrs(exp, t_prev))
            t_d = pd.Timestamp(d) + pd.Timedelta(hours=15, minutes=30)
            iv1 = iv_put(max(float(row.close), 0.01), float(hd.iloc[-1]) * f, K, yrs(exp, t_d))
            iv1 = iv0 if np.isnan(iv1) else iv1
            if not np.isnan(iv0):
                ti = r.bar_end
                to = (
                    pd.Timestamp(d) + pd.Timedelta(hours=15, minutes=14)
                    if r.reason == "time"
                    else r.t_out
                )
                o["pe_bs"] = float(
                    bs_put(o["spot_in"], K, yrs(exp, ti), iv0 + (iv1 - iv0) * frac(ti))
                )
                o["px_bs"] = float(
                    bs_put(o["spot_out"], K, yrs(exp, to), iv0 + (iv1 - iv0) * frac(to))
                )
    # OI at the signal minute
    s = (
        D[D.strike == K].copy()
        if len(D)
        else pd.DataFrame(columns=["ts", "strike_offset", "close", "volume", "oi"])
    )
    if len(s):
        s["ao"] = s.strike_offset.abs()
        s = s.sort_values(["ts", "ao"]).drop_duplicates("ts")
        s["traded"] = s.volume.fillna(0) > 0
    so = s[s.ts <= r.bar_end] if len(s) else s
    if len(so) and so.oi.iloc[-1] > 0:
        o["oi_lots"], o["oi_src"] = so.oi.iloc[-1] / lot, "dhan"
    elif p0 is not None and len(p0) and p0.oi.notna().any():
        o["oi_lots"], o["oi_src"] = float(p0.oi.iloc[0]) / lot, "bhav_prev"
    if o["status"]:
        return o, need
    if fs is None:
        o["status"] = "not_fetched"
        return o, need
    if fs == "empty" or D.empty:
        o["status"] = "dhan_no_data"
        return o, need
    day = pd.Timestamp(d)
    t_exit = day + pd.Timedelta(hours=15, minutes=14) if r.reason == "time" else r.t_out
    win = (
        s[(s.ts >= r.bar_end) & (s.ts <= r.bar_end + timedelta(minutes=ENTRY_CAP))] if len(s) else s
    )
    if len(win) == 0:
        o["status"] = "out_of_band_entry"
        return o, need
    tr = s[(s.ts >= r.bar_end) & (s.ts < max(t_exit, r.bar_end + timedelta(minutes=1))) & s.traded]
    if tr.empty:
        o["status"] = "no_trade_before_exit"
        return o, need
    ti = tr.ts.iloc[0]
    o.update(
        pe_real=float(tr.close.iloc[0]), in_ts=ti, in_wait=(ti - r.bar_end).total_seconds() / 60
    )
    if o["in_wait"] > ENTRY_CAP:
        o["fallback"] += "entry_late;"
    o["status"] = "priced"
    ex = s[
        (s.ts >= max(t_exit, ti + timedelta(minutes=1)))
        & (s.ts <= day + pd.Timedelta(hours=15, minutes=29))
    ]
    ext = ex[ex.traded]
    intr = max(K - o["spot_out"], 0.0)
    if len(ext):
        o.update(px_real=float(ext.close.iloc[0]), out_ts=ext.ts.iloc[0])
    elif len(ex):
        o.update(px_real=max(o["bhav_close"], intr), out_ts=t_exit)
        o["fallback"] += "exit_bhav;"
    else:
        iv = iv_put(o["pe_real"], o["spot_in"], K, yrs(exp, ti))
        px = (
            intr
            if np.isnan(iv)
            else max(intr, float(bs_put(o["spot_out"], K, yrs(exp, t_exit), iv)))
        )
        o.update(px_real=px, out_ts=t_exit)
        o["fallback"] += "exit_beyond_band;"
    return o, need


rows, need_fetch = [], []
for d, g in S.groupby("date"):
    month = str(d)[:7]
    attempts = 0
    for r in g.itertuples():
        mnet = sum(
            x["real10"]
            for x in rows
            if x["month"] == month
            and not np.isnan(x["real10"])
            and x["taken"]
            and (str(x["date"]) < str(d) or pd.Timestamp(x["out_ts"]) <= r.bar_end)
        )
        base = dict(r._asdict())
        base.pop("Index")
        base.update(month=month, taken=False, skip="", real10=np.nan)
        if mnet <= -MONTH_STOP:
            base["skip"] = "monthly_stop"
            rows.append(base)
            continue
        if attempts >= MAX_TRADES:
            base["skip"] = "max_trades"
            rows.append(base)
            continue
        o, need = evaluate(r)
        base.update(o)
        if (
            o["status"] == "not_fetched"
            and not np.isnan(o["oi_lots"])
            and o["oi_lots"] < PRESCREEN_LOTS
        ):
            # not fetched and the D-1 bhavcopy OI is far below the broker floor: skip on that (no Dhan call)
            base["skip"] = "oi_below_broker_min"
            base["oi_src"] = "bhav_prev_prescreen"
            rows.append(base)
            continue
        if need:
            need_fetch.append(dict(date=d, symbol=r.symbol))
        if o["status"] in ("not_in_fno", "no_contract_for_expiry"):
            # live: no eligible contract -> journalled skip, no slot spent
            base["skip"] = "not_in_fno" if o["status"] == "not_in_fno" else "no_option_contract"
            rows.append(base)
            continue
        if o["status"] == "not_fetched":
            attempts += 1  # tentatively holds a slot until fetched (keeps the fetch list minimal)
            base["skip"] = "not_fetched"
            rows.append(base)
            continue
        if not np.isnan(o["oi_lots"]) and o["oi_lots"] < MIN_OI_LOTS:
            base["skip"] = "oi_below_broker_min"
            rows.append(base)
            continue
        attempts += 1
        base["taken"] = True
        if o["status"] == "priced":
            base["real10"] = costs(o["pe_real"], o["px_real"], o["lot"], d, 0.01)
        rows.append(base)

T = pd.DataFrame(rows)
for sl, t in ((0.0, "0"), (0.005, "5"), (0.01, "10"), (0.02, "20")):
    T[f"real{t}"] = [
        costs(a, b, l, d, sl) if not np.isnan(a) else np.nan
        for a, b, l, d in zip(T.pe_real, T.px_real, T.lot, T.date)
    ]
    T[f"bs{t}"] = [
        costs(a, b, l, d, sl) if not np.isnan(a) else np.nan
        for a, b, l, d in zip(T.pe_bs, T.px_bs, T.lot, T.date)
    ]
os.makedirs(OUT, exist_ok=True)
T.to_csv(f"{OUT}/r104_all_signals_eval.csv.gz", index=False)
NF = pd.DataFrame(need_fetch, columns=["date", "symbol"]).drop_duplicates()
NF = NF.merge(S[["date", "symbol", "tradeable_day"]], on=["date", "symbol"])
NF.to_csv(f"{OUT}/r104_need_fetch.csv", index=False)
tk = T[T.taken]
print("signals evaluated", len(T), "taken", len(tk), "need_fetch", len(need_fetch))
print("skips", T.skip.value_counts().to_dict())
print("taken status", tk.status.value_counts().to_dict())
print("fallbacks", tk.fallback.value_counts().to_dict())
