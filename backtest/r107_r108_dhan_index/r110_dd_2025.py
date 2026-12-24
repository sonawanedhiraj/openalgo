# ruff: noqa: B905, C408, E741
"""R110 - out-of-sample: the DD rules, unchanged, on 2025 for NIFTY, BANKNIFTY, SENSEX (#819).

Same signal (spot_pass), same option leg and fill rules as R107/R109. Signals use Dhan
index 1m (dhan_index_1m_2025.parquet, 2024-12-01..2025-12-31; December 2024 is warm-up).
Expiry days are detected from the data (stored expiry_date is NULL before 2026), so
2025's day changes (Thursday to Tuesday and back) need no calendar. Sizing uses 2026 lots and
the 2026 Zerodha charge model, so 2025 and 2026 compare directly.

Pre-registered (issue #819): an edge only if the pooled 2025 total at 1% slip is > 0, t >= 2.

  uv run python r110_dd_2025.py [YEAR]      (default 2025; 2026 reruns the same pipeline)
"""

from __future__ import annotations

import sys

import duckdb
import numpy as np
import pandas as pd
import spot_pass as sp
from common import HERE, OPT_DB, OUT, load_options, official_daily
from r107_dd_nifty_options import Book
from r109_dd_bnf_sensex import net, price_trades, tstat

CFG = {
    "NIFTY": {"lot": 65, "step": 50, "exch": "NFO"},
    "BANKNIFTY": {"lot": 30, "step": 100, "exch": "NFO"},
    "SENSEX": {"lot": 20, "step": 100, "exch": "BFO"},
}
SLIPS = [0.0, 0.005, 0.01, 0.02]


def one_min(year: int) -> pd.DataFrame:
    return pd.read_parquet(HERE / f"dhan_index_1m_{year}.parquet")


def five_min(m: pd.DataFrame, u: str) -> pd.DataFrame:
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


# Detection misfires, checked by hand: 2025-04-04 is the volatility spike after the
# 2025-04-03 expiry (crash day), not an expiry; NIFTY's Diwali expiry 2025-10-20 (Monday,
# moved off the 10-21 Muhurat session) is missed by the jump rule.
EXPIRY_FIX = {"drop": {"2025-04-04"}, "add": {"NIFTY": {"2025-10-20"}}}


def expiry_dates(u: str, start: str, end: str) -> set:
    """Expiry days from the data: the stored expiry_date is NULL before 2026, so an
    expiry day is one whose 15:10 ATM straddle (per unit of spot) is followed by a
    next-day 09:30 straddle more than 2.2x larger - the expiry_code-1 contract rolled."""
    con = duckdb.connect(str(OPT_DB), read_only=True)
    d = con.sql(
        f"""with x as (select ts::date d, strftime(ts,'%H:%M') hm, close, spot from options_ohlcv
              where underlying='{u}' and expiry_code=1 and strike_offset=0
                and ts>='{start}' and ts<'{end}' and strftime(ts,'%H:%M') in ('09:30','15:10')),
            s as (select d, hm, sum(close)/avg(spot) r from x group by 1,2),
            p as (select d, max(case when hm='15:10' then r end) late,
                         max(case when hm='09:30' then r end) early from s group by 1),
            z as (select *, lead(early) over (order by d) nxt from p)
            select d from z where nxt > 2.2*late"""
    ).df()
    con.close()
    out = {str(x)[:10] for x in d.d} - EXPIRY_FIX["drop"]
    out |= EXPIRY_FIX["add"].get(u, set())
    return {pd.Timestamp(x).date() for x in out if start <= x < end}


def main(year: int = 2025):
    OUT.mkdir(exist_ok=True)
    pd.set_option("display.width", 220)
    start, end = f"{year}-01-01", f"{year + 1}-01-01"
    m1 = one_min(year)
    summary, pooled = [], []
    for u, c in CFG.items():
        spot = five_min(m1, u)
        df = sp.add_indicators(spot, official_daily(u))
        t = sp.backtest(df)
        t["is_expiry_day"] = pd.to_datetime(t["day"]).dt.date.isin(expiry_dates(u, start, end))
        t = t[pd.to_datetime(t.entry_time) >= start].reset_index(drop=True)
        ndays = spot[spot.date >= start].date.dt.date.nunique()
        opt = load_options(u, start, end)
        book = Book(opt)
        s1 = m1[m1.symbol == u].drop_duplicates("ts").set_index("ts")["close"]
        p = price_trades(t, book, c["step"], 0, s1)
        p.to_csv(OUT / f"r110_{year}_{u}_trades_ATM.csv", index=False)
        pr = p.dropna(subset=["entry_prem", "exit_prem"]).copy()
        print(
            f"\n===== {u} {year}: {ndays} days, {len(t)} trades, spot pts {t.points.sum():.0f}, "
            f"priced {len(pr)}/{len(p)} {pr.exit_basis.value_counts().to_dict()}, "
            f"expiry-day trades {int(t.is_expiry_day.sum())}"
        )
        unp = p[p.entry_prem.isna() | p.exit_prem.isna()]
        if len(unp):
            print(unp[["entry_time", "type", "strike", "spot_pts"]].to_string(index=False))
        for s in SLIPS:
            pr["net"] = net(pr, s, c["lot"], c["exch"])
            if s == 0.01:
                pooled.append(pr.assign(u=u)[["entry_time", "u", "side", "net"]])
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
                        "slip": s,
                        "group": grp,
                        "trades": len(g),
                        "win_pct": round(100 * (g.net > 0).mean(), 1),
                        "net_rs": round(g.net.sum()),
                        "per_trade": round(g.net.mean()),
                        "t": tstat(g.net),
                        "max_dd": round((eq - eq.cummax()).min()),
                        "spot_pts": round(g.spot_pts.sum()),
                    }
                )
        q = pr.copy()
        q["n1"] = net(q, 0.01, c["lot"], c["exch"])
        q["L"] = q.n1.where(q.side == 1, 0)
        q["S"] = q.n1.where(q.side == -1, 0)
        q["m"] = q.entry_time.dt.strftime("%Y-%m")
        mo = q.groupby("m").agg(
            trades=("n1", "size"),
            wins=("n1", lambda x: (x > 0).sum()),
            spot_pts=("spot_pts", "sum"),
            net_1pct=("n1", "sum"),
            long=("L", "sum"),
            short=("S", "sum"),
        )
        mo["cum"] = mo.net_1pct.cumsum()
        mo.to_csv(OUT / f"r110_{year}_{u}_monthly_ATM.csv")
        print(mo.round(0).astype(int).to_string())
        top = q.sort_values("n1", ascending=False)
        print(f"top5 {round(top.n1.head(5).sum())}, rest {round(top.n1.iloc[5:].sum())}")
    s = pd.DataFrame(summary)
    s.to_csv(OUT / f"r110_{year}_summary.csv", index=False)
    print(s[(s.slip == 0.01) | (s.group == "ALL")].to_string(index=False))
    P = pd.concat(pooled)
    eq = P.sort_values("entry_time").net.cumsum()
    for lbl, g in [
        ("POOLED", P),
        ("pooled long", P[P.side == 1]),
        ("pooled short", P[P.side == -1]),
    ]:
        print(
            f"{lbl}: n {len(g)}, net {round(g.net.sum())}, t {tstat(g.net)}, "
            f"win {round(100 * (g.net > 0).mean(), 1)}%"
        )
    print("pooled maxDD", round((eq - eq.cummax()).min()))
    P["m"] = P.entry_time.dt.strftime("%m")
    print(P.groupby("m").net.sum().round(0).astype(int).to_dict())
    print("pre-registered pass:", bool(P.net.sum() > 0 and tstat(P.net) >= 2), np.nan)


if __name__ == "__main__":
    sys.exit(main(int(sys.argv[1]) if len(sys.argv) > 1 else 2025))
