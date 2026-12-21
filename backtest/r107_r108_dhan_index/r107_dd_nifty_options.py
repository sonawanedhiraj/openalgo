# ruff: noqa: B905, C408, E741
"""R107 - DD Nifty 4-filter signal traded as NIFTY weekly options on REAL Dhan bars, 2026.

Signals: the R101-DD spot pass rules (spot_pass.py, unchanged) on NIFTY 5m spot.
  Kite cache (R77/R101) up to 2026-11-12, Dhan index 1m resampled to 5m after.
Option leg: buy 1 lot (65) of the nearest weekly (Dhan expiry_code 1) CE for a
  long / PE for a short. Strike = Dhan's ATM (offset 0) at the minute before
  entry, shifted by --moneyness steps (+1 = one strike ITM). The same absolute
  strike is held to the exit.
Prices: the spot rule enters/exits at a 5m bar OPEN t. The option price at
  instant t is the CLOSE of the 1m bar starting t-1 (that bar ends at t). If
  that minute did not trade, the next traded minute up to t+2 is used.
  A contract that left the ATM+-10 band is priced at intrinsic (a lower bound
  for a long option) and counted.

  uv run python r107_dd_nifty_options.py
"""

from __future__ import annotations

import sys
from datetime import date

import numpy as np
import pandas as pd
import spot_pass as sp
from common import (
    EXCH,
    HERE,
    LOT,
    MAIN_REPO,
    OUT,
    load_options,
    official_daily,
    option_leg_charges,
    slip_buy,
    slip_sell,
)

YEAR_START, YEAR_END = "2026-01-01", "2026-12-19"
KITE_END = pd.Timestamp("2026-11-13")
SLIPS = [0.0, 0.005, 0.01, 0.02]
U = "NIFTY"


def dhan_5m() -> pd.DataFrame:
    m = pd.read_parquet(HERE / "dhan_index_1m.parquet")
    m = m[m.symbol == U].drop_duplicates("ts").sort_values("ts").reset_index(drop=True)
    mins = m.ts.dt.hour * 60 + m.ts.dt.minute - (9 * 60 + 15)
    m = m[(mins >= 0) & (mins < 375)].copy()
    mins = mins[m.index]
    m["date"] = m.ts.dt.normalize() + pd.to_timedelta(9 * 60 + 15 + (mins // 5) * 5, unit="m")
    b = (
        m.groupby("date")
        .agg(
            open=("open", "first"),
            high=("high", "max"),
            low=("low", "min"),
            close=("close", "last"),
        )
        .reset_index()
    )
    n = b.groupby(b.date.dt.date).date.transform("size")
    return b[n >= 70].reset_index(drop=True)


def signals() -> tuple[pd.DataFrame, dict]:
    kite = sp.load_csv(MAIN_REPO / "backtest" / "r101_dd_nifty" / "data" / "nifty_spot_5min.csv")
    dh = dhan_5m()
    # overlap check: same 5m bars from both vendors
    ov = kite.merge(dh, on="date", suffixes=("_k", "_d"))
    check = {
        "overlap_bars": len(ov),
        "close_absdiff_median": float((ov.close_k - ov.close_d).abs().median()),
        "close_absdiff_p99": float((ov.close_k - ov.close_d).abs().quantile(0.99)),
    }
    spot = pd.concat([kite[kite.date < KITE_END], dh[dh.date >= KITE_END]], ignore_index=True)
    t_of = spot.date.dt.time
    spot = spot[(t_of >= sp.time(9, 15)) & (t_of <= sp.time(15, 25))].reset_index(drop=True)
    df = sp.add_indicators(spot, official_daily("NIFTY"))
    exp = sp.expiry_days(sorted(df["day"].unique()))
    t = sp.backtest(df)
    t["is_expiry_day"] = t["day"].isin(exp)

    # signal reproducibility: Dhan-only run vs Kite trades on the overlap window
    dd = sp.add_indicators(dh, official_daily("NIFTY"))
    td = sp.backtest(dd)
    win = (pd.to_datetime(td.entry_time) >= "2026-10-15") & (
        pd.to_datetime(td.entry_time) < KITE_END
    )
    kt = t[
        (pd.to_datetime(t.entry_time) >= "2026-10-15") & (pd.to_datetime(t.entry_time) < KITE_END)
    ]
    a = set(zip(pd.to_datetime(kt.entry_time), kt.side))
    b = set(zip(pd.to_datetime(td[win].entry_time), td[win].side))
    check.update(
        {"kite_trades_overlap": len(a), "dhan_trades_overlap": len(b), "same_trades": len(a & b)}
    )
    t = t[(pd.to_datetime(t.entry_time) >= YEAR_START)].reset_index(drop=True)
    return t, check


class Book:
    """Per (option_type, strike) traded-close lookup."""

    def __init__(self, opt: pd.DataFrame):
        opt = opt[opt.volume > 0]
        self.px = {
            k: g.set_index("ts")["close"].sort_index()
            for k, g in opt.groupby(["option_type", "strike"])
        }
        atm = opt[opt.strike_offset == 0]
        self.atm = atm.groupby("ts")["strike"].first()
        self.spot = opt.groupby("ts")["spot"].first()

    def price(self, ot: str, k: float, t: pd.Timestamp):
        s = self.px.get((ot, float(k)))
        if s is None:
            return None, None
        for lag in (-1, 0, 1, 2):
            ts = t + pd.Timedelta(minutes=lag)
            if ts in s.index:
                return float(s.loc[ts]), lag
        return None, None


def price_trades(t: pd.DataFrame, opt: pd.DataFrame, moneyness: int) -> pd.DataFrame:
    book = Book(opt)
    rows = []
    for r in t.itertuples():
        et, xt = pd.Timestamp(r.entry_time), pd.Timestamp(r.exit_time)
        ot = "CE" if r.side == 1 else "PE"
        ref = et - pd.Timedelta(minutes=1)
        atm = book.atm.get(ref)
        if atm is None:
            near = book.atm[
                (book.atm.index >= ref - pd.Timedelta(minutes=3)) & (book.atm.index <= et)
            ]
            atm = near.iloc[0] if len(near) else None
        rec = {
            "entry_time": et,
            "exit_time": xt,
            "side": r.side,
            "type": ot,
            "reason": r.reason,
            "is_expiry_day": r.is_expiry_day,
            "spot_pts": r.points,
            "strike": np.nan,
            "entry_prem": np.nan,
            "exit_prem": np.nan,
            "exit_basis": None,
        }
        if atm is not None:
            k = float(atm) - r.side * moneyness * 50  # ITM: CE lower strike, PE higher
            rec["strike"] = k
            ep, _ = book.price(ot, k, et)
            xp, _ = book.price(ot, k, xt)
            if xp is not None:
                rec["exit_basis"] = "traded"
            elif ep is not None:
                sx = book.spot.get(xt - pd.Timedelta(minutes=1), np.nan)
                if not np.isnan(sx):
                    xp = max(0.0, (sx - k) if ot == "CE" else (k - sx))
                    rec["exit_basis"] = "intrinsic"
            rec["entry_prem"], rec["exit_prem"] = ep, xp
        rows.append(rec)
    return pd.DataFrame(rows)


def net(p: pd.DataFrame, s: float) -> pd.Series:
    q = LOT[U]
    buy = p.entry_prem.map(lambda x: slip_buy(x, s)) * q
    sell = p.exit_prem.map(lambda x: slip_sell(x, s)) * q
    ch = [option_leg_charges(b, v, EXCH[U]) for b, v in zip(buy, sell)]
    return sell - buy - pd.Series(ch, index=p.index)


def summarize(p: pd.DataFrame, label: str) -> pd.DataFrame:
    pr = p.dropna(subset=["entry_prem", "exit_prem"]).copy()
    out = []
    for s in SLIPS:
        pr["net"] = net(pr, s)
        for grp, g in [
            ("ALL", pr),
            ("long/CE", pr[pr.side == 1]),
            ("short/PE", pr[pr.side == -1]),
            ("expiry_day", pr[pr.is_expiry_day]),
            ("non_expiry", pr[~pr.is_expiry_day]),
            ("exit=eod", pr[pr.reason == "eod"]),
            ("exit=st_flip", pr[pr.reason == "st_flip"]),
        ]:
            if g.empty:
                continue
            eq = g.sort_values("entry_time").net.cumsum()
            out.append(
                {
                    "variant": label,
                    "slip_per_leg": s,
                    "group": grp,
                    "trades": len(g),
                    "win_pct": round(100 * (g.net > 0).mean(), 1),
                    "gross_rs": round(((g.exit_prem - g.entry_prem) * LOT[U]).sum()),
                    "net_rs": round(g.net.sum()),
                    "net_per_trade": round(g.net.mean()),
                    "t_stat": round(g.net.mean() / g.net.std() * np.sqrt(len(g)), 2)
                    if len(g) > 2
                    else np.nan,
                    "max_dd_rs": round((eq - eq.cummax()).min()),
                    "spot_pts": round(g.spot_pts.sum(), 1),
                    "prem_pts": round((g.exit_prem - g.entry_prem).sum(), 1),
                }
            )
    return pd.DataFrame(out)


def main():
    OUT.mkdir(exist_ok=True)
    t, check = signals()
    print("signal check:", check)
    print(f"2026 trades: {len(t)}  ({t.entry_time.min()} -> {t.entry_time.max()})")
    opt = load_options(U, YEAR_START, YEAR_END)
    print("option rows:", len(opt))
    allsum = []
    for mny, lbl in [(0, "ATM"), (1, "ITM1"), (-1, "OTM1")]:
        p = price_trades(t, opt, mny)
        p.to_csv(OUT / f"r107_trades_{lbl}.csv", index=False)
        priced = p.dropna(subset=["entry_prem", "exit_prem"])
        print(
            f"\n{lbl}: priced {len(priced)}/{len(p)}  exit basis {priced.exit_basis.value_counts().to_dict()}"
        )
        unp = p[p.entry_prem.isna() | p.exit_prem.isna()]
        if len(unp):
            print(
                "  unpriced:",
                unp[["entry_time", "type", "strike", "spot_pts"]].to_string(index=False),
            )
        allsum.append(summarize(p, lbl))
        if lbl == "ATM":
            q = priced.copy()
            q["net_1pct"] = net(q, 0.01)
            q["month"] = q.entry_time.dt.to_period("M")
            m = q.groupby("month").agg(
                trades=("net_1pct", "size"),
                net_1pct=("net_1pct", "sum"),
                spot_pts=("spot_pts", "sum"),
            )
            m.to_csv(OUT / "r107_monthly_ATM.csv")
            print(m.round(0).to_string())
    s = pd.concat(allsum)
    s.to_csv(OUT / "r107_summary.csv", index=False)
    pd.set_option("display.width", 220)
    print(
        s[s.group.isin(["ALL", "long/CE", "short/PE", "expiry_day", "non_expiry"])].to_string(
            index=False
        )
    )
    pd.Series(check).to_csv(OUT / "r107_signal_check.csv")


if __name__ == "__main__":
    sys.exit(main())
