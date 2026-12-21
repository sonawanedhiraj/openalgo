# ruff: noqa: B905, C408, E741
"""R108 - cas_320_expiry_straddle (#740) on REAL Dhan weekly-option bars, 2026 expiry days.

Primary (pre-registered in strategies/cas_320_expiry_straddle/PLAN.md, video-faithful):
  strike  = ATM from the 15:15:00 spot (close of the 15:14 bar's spot field)
  entry   = buy CE+PE at 15:20:00 -> CLOSE of the 15:19 1m bar (ends 15:20:00)
  target  = sell both when combined value net of charges >= 2x cost
            (checked on every 1m close 15:20..15:27 = instants 15:21..15:28)
  hard    = 15:28:00 -> close of the 15:27 bar
Variants: hold to settlement (intrinsic at the closing price), exit 15:25,
  1.5x / 3x / no target, entry 15:21 / 15:22, entry 15:15 (before the auction).
Expiry days: the nearest weekly (expiry_code 1) contract is the expiring one
  on expiry day; a day is accepted as expiry only if the 15:39 ATM straddle is
  within 5 points of intrinsic at the closing price (the market's own answer).
Slippage per leg 0 / 1% / 3% (min 1 tick). Settlement uses the OFFICIAL
  index close (Dhan daily bar): before CAS (2026-08-03) it was a 30-min
  weighted average, not the last spot print (they differ by up to ~300 pts). Settlement: an ITM leg is
  exercised (0.15% STT on intrinsic, one order), an OTM leg expires (one order).

  uv run python r108_cas_straddle.py
"""

from __future__ import annotations

import sqlite3
import sys
from datetime import timedelta

import numpy as np
import pandas as pd
from common import (
    EXCH,
    HERE,
    LOT,
    MAIN_REPO,
    OUT,
    STEP,
    load_options,
    option_leg_charges,
    slip_buy,
    slip_sell,
)

CAS_START = pd.Timestamp("2026-08-03")
SLIPS = [0.0, 0.01, 0.03]


def hm(d, s):
    return pd.Timestamp(f"{d} {s}")


def expiry_days(opt: pd.DataFrame, u: str) -> list:
    """Calendar rule: NIFTY Tuesday, SENSEX Thursday, moved to the prior trading
    day on a holiday. Sanity: the 15:29 ATM straddle's time value must be under
    25% of the next trading day's 09:20 ATM straddle (the next weekly)."""
    wd = 1 if u == "NIFTY" else 3
    tdays = sorted(set(opt.ts.dt.date))
    tset = set(tdays)
    cands = set()
    for d in tdays:
        nominal = d - timedelta(days=d.weekday()) + timedelta(days=wd)
        e = nominal
        while e not in tset and e > nominal - timedelta(days=6):
            e -= timedelta(days=1)
        if e in tset:
            cands.add(e)
    atm = opt[opt.strike_offset == 0]
    out = []
    for d in sorted(cands):
        a = atm[atm.ts == hm(d, "15:29")]
        nxt = [x for x in tdays if x > d]
        if len(a) < 2:
            continue
        tv = float(a.close.sum()) - abs(float(a.spot.iloc[0]) - float(a.strike.iloc[0]))
        if nxt:
            b = atm[atm.ts == hm(nxt[0], "09:20")]
            if len(b) == 2 and tv > 0.25 * float(b.close.sum()):
                print(
                    f"  {u} {d}: calendar expiry rejected, time value {tv:.1f} vs next-week {b.close.sum():.1f}"
                )
                continue
        out.append(d)
    return out


def run_day(
    g: pd.DataFrame,
    u: str,
    d,
    entry_hm: str,
    exit_hm: str | None,
    target: float | None,
    settle: bool,
    slip: float,
    strike_hm: str = "15:14",
    settle_px: float | None = None,
) -> dict | None:
    q = LOT[u]
    ex = EXCH[u]
    sp = g[(g.ts == hm(d, strike_hm))].spot
    if sp.empty:
        return None
    s1515 = float(sp.iloc[0])
    k = round(s1515 / STEP[u]) * STEP[u]
    legs = {}
    for ot in ("CE", "PE"):
        s = (
            g[(g.option_type == ot) & (g.strike == k) & (g.volume > 0)]
            .set_index("ts")["close"]
            .sort_index()
        )
        legs[ot] = s
    et = hm(d, entry_hm) - pd.Timedelta(minutes=1)
    if any(et not in legs[ot].index for ot in legs):
        return None
    ep = {ot: legs[ot].loc[et] for ot in legs}
    buy = {ot: slip_buy(ep[ot], slip) * q for ot in legs}
    cost = sum(buy.values())
    last_print = float(g[g.ts == g.ts.max()].spot.iloc[0])
    settle_spot = settle_px if settle_px is not None else last_print
    rec = {
        "date": d,
        "underlying": u,
        "strike": k,
        "spot_1515": s1515,
        "settle_spot": settle_spot,
        "last_print": last_print,
        "entry_ce": ep["CE"],
        "entry_pe": ep["PE"],
        "cost_rs": cost,
    }
    exit_t, xp, how = None, None, None
    if target is not None:
        stop = hm(d, exit_hm or "15:28") - pd.Timedelta(minutes=1)
        t = et + pd.Timedelta(minutes=1)
        while t <= stop:
            if all(t in legs[ot].index for ot in legs):
                px = {ot: legs[ot].loc[t] for ot in legs}
                sell = {ot: slip_sell(px[ot], slip) * q for ot in legs}
                ch = sum(option_leg_charges(buy[ot], sell[ot], ex) for ot in legs)
                if sum(sell.values()) - ch >= target * cost:
                    exit_t, xp, how = t, px, "target"
                    break
            t += pd.Timedelta(minutes=1)
    if exit_t is None and exit_hm is not None and not settle:
        xt = hm(d, exit_hm) - pd.Timedelta(minutes=1)
        xp = {}
        for ot in legs:
            s = legs[ot][legs[ot].index <= xt]
            xp[ot] = (
                float(s.iloc[-1])
                if len(s) and s.index[-1] >= xt - pd.Timedelta(minutes=2)
                else None
            )
        if any(v is None for v in xp.values()):
            return None
        exit_t, how = xt, "time"
    if exit_t is not None:
        sell = {ot: slip_sell(xp[ot], slip) * q for ot in legs}
        ch = sum(option_leg_charges(buy[ot], sell[ot], ex) for ot in legs)
        proceeds = sum(sell.values())
        rec.update(
            {
                "exit": how,
                "exit_at": exit_t.strftime("%H:%M"),
                "exit_ce": xp["CE"],
                "exit_pe": xp["PE"],
            }
        )
    else:  # settlement
        intr = {"CE": max(0.0, settle_spot - k), "PE": max(0.0, k - settle_spot)}
        proceeds = sum(intr[ot] * q for ot in legs)
        ch = sum(
            option_leg_charges(buy[ot], 0.0, ex, orders=1) + 0.0015 * intr[ot] * q for ot in legs
        )
        rec.update(
            {"exit": "settle", "exit_at": "close", "exit_ce": intr["CE"], "exit_pe": intr["PE"]}
        )
    rec["charges_rs"] = ch
    rec["net_rs"] = proceeds - cost - ch
    rec["mult"] = (proceeds - ch) / cost if cost else np.nan
    return rec


VARIANTS = {
    "P_primary_2x_1528": dict(entry_hm="15:20", exit_hm="15:28", target=2.0, settle=False),
    "V_hold_settle": dict(entry_hm="15:20", exit_hm=None, target=None, settle=True),
    "V_2x_then_settle": dict(entry_hm="15:20", exit_hm="15:39", target=2.0, settle=True),
    "V_time_1528": dict(entry_hm="15:20", exit_hm="15:28", target=None, settle=False),
    "V_time_1525": dict(entry_hm="15:20", exit_hm="15:25", target=None, settle=False),
    "V_1.5x_1528": dict(entry_hm="15:20", exit_hm="15:28", target=1.5, settle=False),
    "V_3x_1528": dict(entry_hm="15:20", exit_hm="15:28", target=3.0, settle=False),
    "V_entry1521_2x": dict(entry_hm="15:21", exit_hm="15:28", target=2.0, settle=False),
    "V_entry1522_2x": dict(entry_hm="15:22", exit_hm="15:28", target=2.0, settle=False),
    "V_entry1515_2x": dict(entry_hm="15:15", exit_hm="15:28", target=2.0, settle=False),
}


def recorded_sessions() -> pd.DataFrame:
    c = sqlite3.connect(f"file:{MAIN_REPO / 'db' / 'openalgo.db'}?mode=ro", uri=True)
    df = pd.read_sql(
        "select trade_date, underlying, atm_strike, close_1515, straddle_ask_1520, "
        "straddle_bid_1520, combined_bid_1528, settle, settle_intrinsic, spread_pct_1520 "
        "from cas_straddle_sessions",
        c,
    )
    c.close()
    df["date"] = pd.to_datetime(df.trade_date).dt.date
    return df


def main():
    OUT.mkdir(exist_ok=True)
    rows, exp_list = [], {}
    for u in ("NIFTY", "SENSEX"):
        opt = load_options(u, "2026-01-01", "2026-12-19", time_from="15:10")
        nxt = load_options(u, "2026-01-01", "2026-12-19", time_from="09:20")
        nxt = nxt[nxt.ts.dt.strftime("%H:%M") == "09:20"]
        days = expiry_days(pd.concat([opt, nxt]), u)
        exp_list[u] = days
        print(u, "expiry days:", len(days), days[0], "->", days[-1])
        dly = pd.read_csv(HERE / "dhan_index_daily.csv")
        dly = dly[dly.symbol == u]
        official = dict(zip(pd.to_datetime(dly.date).dt.date, dly.close))
        byday = {d: g for d, g in opt.groupby(opt.ts.dt.date) if d in set(days)}
        for d in days:
            g = byday[d]
            for vname, kw in VARIANTS.items():
                for s in SLIPS:
                    r = run_day(g, u, d, slip=s, settle_px=official.get(d), **kw)
                    if r is None:
                        rows.append(
                            {
                                "date": d,
                                "underlying": u,
                                "variant": vname,
                                "slip": s,
                                "priced": False,
                            }
                        )
                        continue
                    r.update({"variant": vname, "slip": s, "priced": True})
                    rows.append(r)
    t = pd.DataFrame(rows)
    t["regime"] = np.where(pd.to_datetime(t.date) >= CAS_START, "CAS", "pre-CAS")
    t.to_csv(OUT / "r108_trades.csv", index=False)

    p = t[t.priced]
    print("unpriced:", t[~t.priced].groupby(["variant", "underlying"]).size().to_dict())
    agg = []
    for (v, s, reg, u), g in p.groupby(["variant", "slip", "regime", "underlying"]):
        agg.append(
            {
                "variant": v,
                "slip": s,
                "regime": reg,
                "underlying": u,
                "n": len(g),
                "win_pct": round(100 * (g.net_rs > 0).mean(), 1),
                "net_rs": round(g.net_rs.sum()),
                "per_trade": round(g.net_rs.mean()),
                "median": round(g.net_rs.median()),
                "best": round(g.net_rs.max()),
                "cost_med": round(g.cost_rs.median()),
                "ret_on_cost_pct": round(100 * g.net_rs.sum() / g.cost_rs.sum(), 1),
                "hit_2x": int((g.get("exit") == "target").sum()),
            }
        )
    for (v, s, reg), g in p.groupby(["variant", "slip", "regime"]):
        agg.append(
            {
                "variant": v,
                "slip": s,
                "regime": reg,
                "underlying": "BOTH",
                "n": len(g),
                "win_pct": round(100 * (g.net_rs > 0).mean(), 1),
                "net_rs": round(g.net_rs.sum()),
                "per_trade": round(g.net_rs.mean()),
                "median": round(g.net_rs.median()),
                "best": round(g.net_rs.max()),
                "cost_med": round(g.cost_rs.median()),
                "ret_on_cost_pct": round(100 * g.net_rs.sum() / g.cost_rs.sum(), 1),
                "hit_2x": int((g.get("exit") == "target").sum()),
                "t_stat": round(g.net_rs.mean() / g.net_rs.std() * np.sqrt(len(g)), 2),
            }
        )
    a = pd.DataFrame(agg)
    a.to_csv(OUT / "r108_summary.csv", index=False)
    pd.set_option("display.width", 250)
    print(a[(a.underlying == "BOTH") & (a.slip == 0.01)].to_string(index=False))
    print(a[(a.variant == "P_primary_2x_1528")].to_string(index=False))

    # cross-check against the strategy's own recorded sessions
    rec = recorded_sessions()
    prim = p[(p.variant == "P_primary_2x_1528") & (p.slip == 0.0)].copy()
    prim["date"] = pd.to_datetime(prim.date).dt.date
    m = rec.merge(prim, on=["date", "underlying"], how="left")
    m["bt_straddle_1520"] = m.entry_ce + m.entry_pe
    m["diff_vs_ask"] = m.bt_straddle_1520 - m.straddle_ask_1520
    cols = [
        "date",
        "underlying",
        "atm_strike",
        "strike",
        "close_1515",
        "spot_1515",
        "straddle_ask_1520",
        "bt_straddle_1520",
        "diff_vs_ask",
        "settle",
        "settle_spot",
        "spread_pct_1520",
    ]
    m[cols].to_csv(OUT / "r108_recorded_crosscheck.csv", index=False)
    print(m[cols].to_string(index=False))
    print(
        "median |diff| vs recorded ask:",
        round(m.diff_vs_ask.abs().median(), 2),
        " same strike:",
        int((m.atm_strike == m.strike).sum()),
        "/",
        int(m.strike.notna().sum()),
    )


if __name__ == "__main__":
    sys.exit(main())
