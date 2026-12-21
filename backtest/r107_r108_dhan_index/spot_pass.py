# ruff: noqa: B905, C408, E741
"""
R101 — DD Nifty 4-Filter Option Buying — SPOT SIGNAL PASS
=========================================================
Gate test: does the signal capture enough index points on NIFTY spot before
we spend money on real intraday option data? No option pricing here.

Spec (agreed):
  Underlying : NIFTY 50 spot, 5-min candles (Kite instrument_token 256265)
  LONG  (CE) : close > Supertrend(10,3) AND RSI(14) > 70 AND close > R1
               AND close > upper BB(20,2)           -- all on same closed candle
  SHORT (PE) : close < Supertrend AND RSI < 30 AND close < S1 AND close < lower BB
  Entry      : next candle open, entry window 09:20-14:30 (entry bar start time)
  Exit       : Supertrend flips on a candle close -> exit next candle open,
               or forced exit at 15:15 candle open
  Re-entry   : allowed when all 4 conditions fire again (incl. reversal)
  Pivots     : classic, previous trading day's H/L/C from spot
  Sizing     : fixed 1 lot (P&L reported in points; x LOT_SIZE = futures-equiv Rs)
  Expiry     : traded normally; is_expiry_day tag for reporting only

Usage:
  # fetch from Kite and cache (needs KITE_API_KEY, KITE_ACCESS_TOKEN env vars)
  python spot_pass.py --fetch --from 2019-01-01 --to 2026-12-11
  # rerun from cache
  python spot_pass.py
  # or bring your own CSV: columns date,open,high,low,close (IST timestamps)
  python spot_pass.py --csv path\\to\\nifty_5min.csv
"""

from __future__ import annotations

import argparse
import os
from datetime import date, datetime, time, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

# ---------------------------------------------------------------- parameters
NIFTY_TOKEN = 256265
ST_PERIOD, ST_MULT = 10, 3.0
RSI_PERIOD, RSI_LONG, RSI_SHORT = 14, 70.0, 30.0
BB_PERIOD, BB_STD = 20, 2.0
ENTRY_START, ENTRY_END = time(9, 20), time(14, 30)
FORCE_EXIT = time(15, 15)
LOT_SIZE = 75  # set to the current NIFTY lot size
SLIPPAGE_PTS_RT = 0.0  # round-trip points deducted per trade (spot pass: 0)
TUESDAY_EXPIRY_FROM = date(2025, 9, 1)  # NIFTY weekly expiry Thu -> Tue

HERE = Path(__file__).resolve().parent
CACHE = HERE / "data" / "nifty_spot_5min.csv"
OUT = HERE / "out"


# ---------------------------------------------------------------- data
def fetch_kite(start: str, end: str) -> pd.DataFrame:
    from kiteconnect import KiteConnect

    kite = KiteConnect(api_key=os.environ["KITE_API_KEY"])
    kite.set_access_token(os.environ["KITE_ACCESS_TOKEN"])
    s, e = pd.Timestamp(start), pd.Timestamp(end)
    frames, cur = [], s
    while cur <= e:  # Kite: max 100 days per 5-min request
        nxt = min(cur + timedelta(days=99), e)
        rows = kite.historical_data(
            NIFTY_TOKEN, cur.to_pydatetime(), nxt.to_pydatetime(), "5minute"
        )
        if rows:
            frames.append(pd.DataFrame(rows))
        cur = nxt + timedelta(days=1)
    df = pd.concat(frames, ignore_index=True)
    df["date"] = pd.to_datetime(df["date"]).dt.tz_localize(None)
    return df[["date", "open", "high", "low", "close"]].drop_duplicates("date")


def load_csv(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path)
    df["date"] = pd.to_datetime(df["date"])
    if getattr(df["date"].dt, "tz", None) is not None:
        df["date"] = df["date"].dt.tz_localize(None)
    df = df.sort_values("date").reset_index(drop=True)
    t = df["date"].dt.time
    return df[(t >= time(9, 15)) & (t <= time(15, 25))].reset_index(drop=True)


# ---------------------------------------------------------------- indicators
def rma(x: pd.Series, n: int) -> pd.Series:
    return x.ewm(alpha=1.0 / n, adjust=False).mean()


def supertrend(df: pd.DataFrame, n: int, mult: float):
    h, l, c = df["high"].values, df["low"].values, df["close"].values
    prev_c = np.r_[np.nan, c[:-1]]
    tr = np.nanmax(np.vstack([h - l, np.abs(h - prev_c), np.abs(l - prev_c)]), axis=0)
    atr = rma(pd.Series(tr), n).values
    hl2 = (h + l) / 2
    ub, lb = hl2 + mult * atr, hl2 - mult * atr
    fub, flb = ub.copy(), lb.copy()
    st = np.full(len(c), np.nan)
    direction = np.ones(len(c), dtype=int)  # 1 = up (green), -1 = down
    for i in range(1, len(c)):
        fub[i] = ub[i] if (ub[i] < fub[i - 1] or c[i - 1] > fub[i - 1]) else fub[i - 1]
        flb[i] = lb[i] if (lb[i] > flb[i - 1] or c[i - 1] < flb[i - 1]) else flb[i - 1]
        if direction[i - 1] == 1:
            direction[i] = -1 if c[i] < flb[i] else 1
        else:
            direction[i] = 1 if c[i] > fub[i] else -1
        st[i] = flb[i] if direction[i] == 1 else fub[i]
    return st, direction


def rsi(close: pd.Series, n: int) -> pd.Series:
    d = close.diff()
    up, dn = rma(d.clip(lower=0), n), rma(-d.clip(upper=0), n)
    return 100 - 100 / (1 + up / dn.replace(0, np.nan))


def add_indicators(df: pd.DataFrame, daily: pd.DataFrame | None = None) -> pd.DataFrame:
    """daily: official daily bars (index = date, columns H, L, C). When given, the
    pivots use the exchange's official close; otherwise yesterday's last 5m close."""
    df = df.copy()
    df["st"], df["st_dir"] = supertrend(df, ST_PERIOD, ST_MULT)
    df["rsi"] = rsi(df["close"], RSI_PERIOD)
    mid = df["close"].rolling(BB_PERIOD).mean()
    sd = df["close"].rolling(BB_PERIOD).std(ddof=0)
    df["bb_up"], df["bb_lo"] = mid + BB_STD * sd, mid - BB_STD * sd

    df["day"] = df["date"].dt.date
    if daily is None:
        daily = df.groupby("day").agg(H=("high", "max"), L=("low", "min"), C=("close", "last"))
    daily = daily.sort_index()
    p = (daily["H"] + daily["L"] + daily["C"]) / 3
    piv = pd.DataFrame({"r1": 2 * p - daily["L"], "s1": 2 * p - daily["H"]}).shift(1)
    df = df.join(piv, on="day")

    df["long_sig"] = (
        (df["close"] > df["st"])
        & (df["rsi"] > RSI_LONG)
        & (df["close"] > df["r1"])
        & (df["close"] > df["bb_up"])
    )
    df["short_sig"] = (
        (df["close"] < df["st"])
        & (df["rsi"] < RSI_SHORT)
        & (df["close"] < df["s1"])
        & (df["close"] < df["bb_lo"])
    )
    return df


def expiry_days(trading_days: list[date]) -> set[date]:
    """Weekly expiry per week; rolls back to prior trading day on holidays."""
    tset, out = set(trading_days), set()
    for d in trading_days:
        wd = 1 if d >= TUESDAY_EXPIRY_FROM else 3
        nominal = d - timedelta(days=d.weekday()) + timedelta(days=wd)
        e = nominal
        while e not in tset and e > nominal - timedelta(days=6):
            e -= timedelta(days=1)
        if e in tset:
            out.add(e)
    return out


# ---------------------------------------------------------------- backtest
def backtest(df: pd.DataFrame) -> pd.DataFrame:
    trades, pos = [], None
    days = df["day"].values
    t_of = df["date"].dt.time.values
    for i in range(len(df) - 1):
        nxt = i + 1
        same_day = days[nxt] == days[i]
        nxt_t = t_of[nxt]

        # ---- exits (decided on close of bar i, filled at open of bar i+1)
        if pos is not None:
            flip = (pos["side"] == 1 and df.at[i, "st_dir"] == -1) or (
                pos["side"] == -1 and df.at[i, "st_dir"] == 1
            )
            eod = (not same_day) or nxt_t >= FORCE_EXIT
            if flip or eod:
                if same_day:
                    px, xt = df.at[nxt, "open"], df.at[nxt, "date"]
                else:  # safety: no next bar today
                    px, xt = df.at[i, "close"], df.at[i, "date"]
                pts = pos["side"] * (px - pos["entry_px"]) - SLIPPAGE_PTS_RT
                trades.append(
                    {
                        **pos,
                        "exit_time": xt,
                        "exit_px": px,
                        "reason": "st_flip" if flip else "eod",
                        "points": pts,
                    }
                )
                pos = None

        # ---- entries
        if pos is None and same_day and ENTRY_START <= nxt_t <= ENTRY_END:
            side = 1 if df.at[i, "long_sig"] else (-1 if df.at[i, "short_sig"] else 0)
            if side:
                pos = {
                    "side": side,
                    "signal_time": df.at[i, "date"],
                    "entry_time": df.at[nxt, "date"],
                    "entry_px": df.at[nxt, "open"],
                    "st_at_signal": df.at[i, "st"],
                    "day": days[i],
                }
    t = pd.DataFrame(trades)
    if not t.empty:
        t["sl_dist_pts"] = (t["entry_px"] - t["st_at_signal"]).abs()
        t["rs_futeq"] = t["points"] * LOT_SIZE
    return t


# ---------------------------------------------------------------- report
def stats(t: pd.DataFrame) -> dict:
    if t.empty:
        return {"trades": 0}
    w, l = t[t.points > 0].points, t[t.points <= 0].points
    eq = t.points.cumsum()
    return {
        "trades": len(t),
        "win_rate_%": round(100 * len(w) / len(t), 1),
        "avg_win_pts": round(w.mean(), 1) if len(w) else 0,
        "avg_loss_pts": round(l.mean(), 1) if len(l) else 0,
        "payoff": round(w.mean() / -l.mean(), 2) if len(w) and len(l) and l.mean() else np.nan,
        "profit_factor": round(w.sum() / -l.sum(), 2) if l.sum() else np.nan,
        "total_pts": round(t.points.sum(), 1),
        "expectancy_pts": round(t.points.mean(), 2),
        "max_dd_pts": round((eq - eq.cummax()).min(), 1),
        "max_win_pts": round(t.points.max(), 1),
        "max_loss_pts": round(t.points.min(), 1),
        "median_sl_dist_pts": round(t.sl_dist_pts.median(), 1),
    }


def report(df: pd.DataFrame, t: pd.DataFrame) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    t.to_csv(OUT / "trades.csv", index=False)
    if t.empty:
        print("No trades.")
        return
    t["year"] = pd.to_datetime(t["entry_time"]).dt.year
    t["month"] = pd.to_datetime(t["entry_time"]).dt.to_period("M")
    t["side_lbl"] = t["side"].map({1: "LONG/CE", -1: "SHORT/PE"})

    sections = {
        "ALL": stats(t),
        **{f"side={k}": stats(g) for k, g in t.groupby("side_lbl")},
        **{f"expiry_day={k}": stats(g) for k, g in t.groupby("is_expiry_day")},
        **{f"exit={k}": stats(g) for k, g in t.groupby("reason")},
    }
    summary = pd.DataFrame(sections).T
    by_year = pd.DataFrame({y: stats(g) for y, g in t.groupby("year")}).T

    # daily points Sharpe (all trading days, zero on no-trade days)
    all_days = pd.Index(sorted(df["day"].unique()))
    daily = t.groupby("day")["points"].sum().reindex(all_days, fill_value=0.0)
    sharpe = daily.mean() / daily.std() * np.sqrt(252) if daily.std() else np.nan
    monthly = t.groupby("month")["points"].sum()
    trade_days_pct = 100 * (daily != 0).mean()

    summary.to_csv(OUT / "summary.csv")
    by_year.to_csv(OUT / "by_year.csv")
    monthly.to_csv(OUT / "monthly_points.csv")

    pd.set_option("display.width", 200)
    print("\n=== R101 spot pass — NIFTY 5-min ===")
    print(
        f"Period: {df['date'].min():%Y-%m-%d} -> {df['date'].max():%Y-%m-%d}  "
        f"| days with a trade: {trade_days_pct:.1f}%  "
        f"| daily-points Sharpe: {sharpe:.2f}  "
        f"| green months: {100 * (monthly > 0).mean():.0f}%"
    )
    print("\n-- Summary --\n", summary.to_string())
    print("\n-- By year --\n", by_year.to_string())
    print(f"\nFiles written to {OUT.resolve()}")


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch", action="store_true")
    ap.add_argument("--from", dest="start", default="2019-01-01")
    ap.add_argument("--to", dest="end", default=date.today().isoformat())
    ap.add_argument("--csv", type=Path, default=None)
    a = ap.parse_args()

    if a.fetch:
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        fetch_kite(a.start, a.end).to_csv(CACHE, index=False)
    df = load_csv(a.csv or CACHE)
    df = add_indicators(df)
    exp = expiry_days(sorted(df["day"].unique()))
    t = backtest(df)
    if not t.empty:
        t["is_expiry_day"] = t["day"].isin(exp)
    report(df, t)


if __name__ == "__main__":
    main()
