# ruff: noqa: B905, C408, E741
"""R109 - the R107 DD rules, unchanged, on BANKNIFTY and SENSEX options, 2026 (issue #817).

Signals: spot_pass.py rules on 5m bars built from Dhan index 1m
  (dhan_index_1m_2026.parquet, 2025-12-01..2026-12-18; December 2025 is warm-up only).
Option leg: 1 lot of the nearest expiry (Dhan expiry_code 1): BANKNIFTY monthly
  (no weeklies since Nov 2024), SENSEX weekly. CE for a long, PE for a short.
  Strike = Dhan ATM at the minute before entry, held to exit. Fills on traded-minute
  closes only (same Book as R107). Lots 2026: BANKNIFTY 30, SENSEX 20.
Expiry days: BANKNIFTY last Tuesday of the month, SENSEX Thursday, both moved to the
  prior trading day on holidays.

  uv run python r109_dd_bnf_sensex.py
"""

from __future__ import annotations

import sys
from datetime import timedelta

import numpy as np
import pandas as pd
import spot_pass as sp
from common import HERE, OUT, load_options, official_daily, option_leg_charges, slip_buy, slip_sell
from r107_dd_nifty_options import Book

YEAR_START, YEAR_END = "2026-01-01", "2026-12-19"
SLIPS = [0.0, 0.005, 0.01, 0.02]
CFG = {
    "BANKNIFTY": {"lot": 30, "step": 100, "exch": "NFO"},
    "SENSEX": {"lot": 20, "step": 100, "exch": "BFO"},
}


def five_min(u: str) -> pd.DataFrame:
    m = pd.read_parquet(HERE / "dhan_index_1m_2026.parquet")
    m = m[m.symbol == u].drop_duplicates("ts").sort_values("ts").reset_index(drop=True)
    mins = m.ts.dt.hour * 60 + m.ts.dt.minute - (9 * 60 + 15)
    keep = (mins >= 0) & (mins < 375)
    m, mins = m[keep].copy(), mins[keep]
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
    b = b[n >= 70].reset_index(drop=True)
    t = b.date.dt.time
    return b[(t >= sp.time(9, 15)) & (t <= sp.time(15, 25))].reset_index(drop=True)


def expiry_days(u: str, tdays: list) -> set:
    tset, out = set(tdays), set()
    for d in tdays:
        if u == "SENSEX":
            nominal = d - timedelta(days=d.weekday()) + timedelta(days=3)
        else:  # BANKNIFTY monthly: last Tuesday of d's month
            nxt = (d.replace(day=28) + timedelta(days=4)).replace(day=1)
            last = nxt - timedelta(days=1)
            nominal = last - timedelta(days=(last.weekday() - 1) % 7)
        e = nominal
        while e not in tset and e > nominal - timedelta(days=6):
            e -= timedelta(days=1)
        if e in tset:
            out.add(e)
    return out


def price_trades(
    t: pd.DataFrame, book: Book, step: int, moneyness: int, spot1m: pd.Series
) -> pd.DataFrame:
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
            k = float(atm) - r.side * moneyness * step
            rec["strike"] = k
            ep, _ = book.price(ot, k, et)
            xp, _ = book.price(ot, k, xt)
            basis = "traded" if xp is not None else None
            if xp is None and ep is not None:
                # strike left the stored ATM+-10 band: intrinsic = lower bound for a long option
                sx = spot1m.get(xt - pd.Timedelta(minutes=1))
                if sx is not None:
                    xp = max(0.0, (sx - k) if ot == "CE" else (k - sx))
                    basis = "intrinsic"
            rec["entry_prem"], rec["exit_prem"], rec["exit_basis"] = ep, xp, basis
        rows.append(rec)
    return pd.DataFrame(rows)


def net(p: pd.DataFrame, s: float, lot: int, exch: str) -> pd.Series:
    buy = p.entry_prem.map(lambda x: slip_buy(x, s)) * lot
    sell = p.exit_prem.map(lambda x: slip_sell(x, s)) * lot
    ch = [option_leg_charges(b, v, exch) for b, v in zip(buy, sell)]
    return sell - buy - pd.Series(ch, index=p.index)


def tstat(x: pd.Series) -> float:
    return round(x.mean() / x.std() * np.sqrt(len(x)), 2) if len(x) > 2 and x.std() > 0 else np.nan


def main():
    OUT.mkdir(exist_ok=True)
    pd.set_option("display.width", 220)
    summary = []
    for u, c in CFG.items():
        spot = five_min(u)
        days = sorted(spot["date"].dt.date.unique())
        df = sp.add_indicators(spot, official_daily(u))
        t = sp.backtest(df)
        t["is_expiry_day"] = pd.to_datetime(t["day"]).dt.date.isin(expiry_days(u, days))
        t = t[pd.to_datetime(t.entry_time) >= YEAR_START].reset_index(drop=True)
        n26 = sum(1 for d in days if str(d) >= YEAR_START)
        opt = load_options(u, YEAR_START, YEAR_END)
        book = Book(opt)
        m1 = pd.read_parquet(HERE / "dhan_index_1m_2026.parquet")
        spot1m = m1[m1.symbol == u].drop_duplicates("ts").set_index("ts")["close"]
        print(
            f"\n===== {u}: {n26} trading days 2026, {len(t)} trades, spot pts {t.points.sum():.0f}, "
            f"option days {opt.ts.dt.date.nunique()}"
        )
        for mny, lbl in [(0, "ATM"), (1, "ITM1"), (-1, "OTM1")]:
            p = price_trades(t, book, c["step"], mny, spot1m)
            p.to_csv(OUT / f"r109_{u}_trades_{lbl}.csv", index=False)
            pr = p.dropna(subset=["entry_prem", "exit_prem"]).copy()
            if lbl == "ATM":
                print(
                    f"priced {len(pr)}/{len(p)}, exit basis {pr.exit_basis.value_counts().to_dict()}"
                )
                unp = p[p.entry_prem.isna() | p.exit_prem.isna()]
                if len(unp):
                    print(
                        unp[["entry_time", "exit_time", "type", "strike", "spot_pts"]].to_string(
                            index=False
                        )
                    )
            for s in SLIPS:
                pr["net"] = net(pr, s, c["lot"], c["exch"])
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
                    summary.append(
                        {
                            "underlying": u,
                            "strike": lbl,
                            "slip": s,
                            "group": grp,
                            "trades": len(g),
                            "win_pct": round(100 * (g.net > 0).mean(), 1),
                            "net_rs": round(g.net.sum()),
                            "per_trade": round(g.net.mean()),
                            "t": tstat(g.net),
                            "max_dd": round((eq - eq.cummax()).min()),
                            "spot_pts": round(g.spot_pts.sum()),
                            "prem_pts": round((g.exit_prem - g.entry_prem).sum()),
                        }
                    )
            if lbl == "ATM":
                q = pr.copy()
                q["n1"] = net(q, 0.01, c["lot"], c["exch"])
                q["L"] = q.n1.where(q.side == 1, 0)
                q["S"] = q.n1.where(q.side == -1, 0)
                q["m"] = q.entry_time.dt.strftime("%Y-%m")
                m = q.groupby("m").agg(
                    trades=("n1", "size"),
                    wins=("n1", lambda x: (x > 0).sum()),
                    spot_pts=("spot_pts", "sum"),
                    net_1pct=("n1", "sum"),
                    long=("L", "sum"),
                    short=("S", "sum"),
                )
                m["cum"] = m.net_1pct.cumsum()
                m.to_csv(OUT / f"r109_{u}_monthly_ATM.csv")
                print(m.round(0).astype(int).to_string())
    s = pd.DataFrame(summary)
    s.to_csv(OUT / "r109_summary.csv", index=False)
    show = s[(s.slip == 0.01) | ((s.group == "ALL") & (s.strike == "ATM"))]
    print(show.to_string(index=False))


if __name__ == "__main__":
    sys.exit(main())
