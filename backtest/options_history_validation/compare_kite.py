"""Cross-check Dhan expired-options bars against Kite 1m bars (issue #798).

Kite drops expired contracts, so only contracts still listed can be compared.
Run it on a window whose near-expiry contracts are still live.

    # 1. Dhan side (any checkout with services/options_history_backfill.py):
    uv run python -m services.options_history_backfill --underlyings RELIANCE,HDFCBANK,SBIN \
        --from 2026-12-14 --to 2026-12-18 --strikes 3 --db <research.duckdb>
    uv run python -m services.options_history_backfill --underlyings NIFTY \
        --from 2026-12-17 --to 2026-12-18 --strikes 3 --db <research.duckdb>

    # 2. Kite side + compare. Run from the MAIN checkout (it reads the live
    #    db/openalgo.db READ-ONLY for the Zerodha token and SymToken):
    uv run python <this file> --db <research.duckdb> --out <dir>

Read-only on every database except the cache file it writes to ``--out``.
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import time
from datetime import date, datetime
from pathlib import Path

import duckdb
import pandas as pd

sys.path.insert(0, os.getcwd())  # the checkout whose db/ holds openalgo.db

AUTH_NAME = "dheeraj.sonawane"
TICK = 0.05


def contracts_seen(con) -> pd.DataFrame:
    """Every (underlying, flag, code, strike, type, day) Dhan returned."""
    return con.execute(
        """
        SELECT underlying, expiry_flag, expiry_code, strike, option_type,
               CAST(ts AS DATE) AS day, count(*) AS dhan_rows
        FROM options_ohlcv GROUP BY ALL ORDER BY ALL
        """
    ).fetchdf()


def dhan_series(con, r) -> pd.DataFrame:
    """One contract-day from Dhan, offsets pivoted, nearest-ATM row wins."""
    return con.execute(
        """
        SELECT ts, open, high, low, close, volume, oi, strike_offset FROM (
          SELECT *, row_number() OVER (PARTITION BY ts ORDER BY abs(strike_offset)) rn
          FROM options_ohlcv
          WHERE underlying=? AND expiry_flag=? AND expiry_code=? AND strike=?
            AND option_type=? AND CAST(ts AS DATE)=?
        ) WHERE rn=1 ORDER BY ts
        """,
        [r.underlying, r.expiry_flag, int(r.expiry_code), float(r.strike), r.option_type, r.day],
    ).fetchdf()


def kite_symbol(sym_con, underlying: str, strike: float, opt: str, day: date) -> str | None:
    """Nearest listed expiry on/after ``day`` (code 1). Covers the WEEK and
    MONTH near series alike while no expiry falls inside the window."""
    rows = sym_con.execute(
        "SELECT symbol, expiry FROM symtoken WHERE name=? AND exchange='NFO' "
        "AND instrumenttype=? AND strike=?",
        [underlying, opt, float(strike)],
    ).fetchall()
    best = None
    for sym, exp in rows:
        d = datetime.strptime(exp, "%d-%b-%y").date()
        if d >= day and (best is None or d < best[1]):
            best = (sym, d)
    return best[0] if best else None


def kite_bars(symbol: str, day: date, cache: dict) -> pd.DataFrame | None:
    key = f"{symbol}|{day}"
    if key not in cache:
        from database.auth_db import get_auth_token, get_feed_token
        from services.history_service import get_history

        ok, resp, code = get_history(
            symbol=symbol,
            exchange="NFO",
            interval="1m",
            start_date=str(day),
            end_date=str(day),
            auth_token=get_auth_token(AUTH_NAME),
            feed_token=get_feed_token(AUTH_NAME),
            broker="zerodha",
        )
        if not ok or not isinstance(resp, dict):
            print(f"  kite fetch failed {symbol} {day}: {code} {str(resp)[:120]}")
            return None
        cache[key] = resp.get("data") or []
    data = cache[key]
    if not data:
        return pd.DataFrame(columns=["ts", "open", "high", "low", "close", "volume", "oi"])
    df = pd.DataFrame(data)
    df["ts"] = (
        pd.to_datetime(df["timestamp"], unit="s", utc=True)
        .dt.tz_convert("Asia/Kolkata")
        .dt.tz_localize(None)
    )
    if "oi" not in df:
        df["oi"] = None
    return df[["ts", "open", "high", "low", "close", "volume", "oi"]]


def compare(d: pd.DataFrame, k: pd.DataFrame) -> dict:
    m = d.merge(k, on="ts", suffixes=("_d", "_k"))
    out = {"dhan": len(d), "kite": len(k), "matched": len(m)}
    if m.empty:
        return out
    for f in ("open", "high", "low", "close"):
        diff = (m[f + "_d"] - m[f + "_k"]).abs()
        out[f + "_exact"] = int((diff < 1e-6).sum())
        out[f + "_1tick"] = int((diff <= TICK + 1e-9).sum())
        out[f + "_absdiff"] = diff.tolist()
    out["vol_equal"] = int((m.volume_d == m.volume_k).sum())
    if m["oi_k"].notna().any():
        out["oi_equal"] = int((m.oi_d == m.oi_k).sum())
        out["oi_compared"] = int(m["oi_k"].notna().sum())
    dz = d[d.volume == 0]
    out["dhan_zero_vol"] = len(dz)
    out["dhan_zero_vol_in_kite"] = int(dz.ts.isin(k.ts).sum())
    out["kite_zero_vol"] = int((k.volume == 0).sum())
    # Kite minutes inside the span Dhan covered for this contract that Dhan lacks
    if len(d):
        span = k[(k.ts >= d.ts.min()) & (k.ts <= d.ts.max())]
        out["kite_in_span_missing_from_dhan"] = int((~span.ts.isin(d.ts)).sum())
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True, help="research DuckDB written by the Dhan backfill")
    ap.add_argument("--out", required=True, help="dir for kite cache + results")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    cache_path = out / "kite_cache.json"
    cache = json.loads(cache_path.read_text()) if cache_path.exists() else {}

    con = duckdb.connect(a.db, read_only=True)
    sym_con = sqlite3.connect("file:db/openalgo.db?mode=ro", uri=True)
    seen = contracts_seen(con)
    print(f"{len(seen)} contract-days from Dhan")
    rows = []
    seen["day"] = pd.to_datetime(seen["day"]).dt.date
    for i, r in enumerate(seen.itertuples(), 1):
        sym = kite_symbol(sym_con, r.underlying, r.strike, r.option_type, r.day)
        if not sym:
            rows.append(
                {
                    "underlying": r.underlying,
                    "day": str(r.day),
                    "strike": r.strike,
                    "type": r.option_type,
                    "kite_symbol": None,
                }
            )
            continue
        k = kite_bars(sym, r.day, cache)
        if i % 25 == 0:
            cache_path.write_text(json.dumps(cache))
            print(f"  {i}/{len(seen)}")
        if k is None:
            continue
        res = compare(dhan_series(con, r), k)
        rows.append(
            {
                "underlying": r.underlying,
                "day": str(r.day),
                "strike": r.strike,
                "type": r.option_type,
                "kite_symbol": sym,
                **res,
            }
        )
        time.sleep(0.05)
    cache_path.write_text(json.dumps(cache))
    (out / "per_contract_day.json").write_text(json.dumps(rows, default=str))

    # ---- summary per underlying
    df = pd.DataFrame(rows)
    summ = []
    for und, g in df[df.kite_symbol.notna() & (df.get("matched", 0) > 0)].groupby("underlying"):
        tot = int(g.matched.sum())
        absd = [x for lst in g.close_absdiff for x in lst]
        s = {
            "underlying": und,
            "contract_days": len(g),
            "dhan_rows": int(g.dhan.sum()),
            "matched_minutes": tot,
            "close_exact_pct": round(100 * g.close_exact.sum() / tot, 2),
            "close_1tick_pct": round(100 * g.close_1tick.sum() / tot, 2),
            "open_exact_pct": round(100 * g.open_exact.sum() / tot, 2),
            "high_exact_pct": round(100 * g.high_exact.sum() / tot, 2),
            "low_exact_pct": round(100 * g.low_exact.sum() / tot, 2),
            "close_absdiff_median": round(float(pd.Series(absd).median()), 4),
            "close_absdiff_p99": round(float(pd.Series(absd).quantile(0.99)), 4),
            "close_absdiff_max": round(float(max(absd)), 4),
            "volume_equal_pct": round(100 * g.vol_equal.sum() / tot, 2),
            "dhan_zero_vol": int(g.dhan_zero_vol.sum()),
            "dhan_zero_vol_present_in_kite": int(g.dhan_zero_vol_in_kite.sum()),
            "kite_zero_vol": int(g.kite_zero_vol.sum()),
            "kite_in_span_missing_from_dhan": int(g.kite_in_span_missing_from_dhan.sum()),
        }
        if "oi_compared" in g and g.oi_compared.fillna(0).sum():
            s["oi_equal_pct"] = round(100 * g.oi_equal.sum() / g.oi_compared.sum(), 2)
        summ.append(s)
    nomatch = df[df.kite_symbol.isna()]
    (out / "summary.json").write_text(
        json.dumps(
            {"by_underlying": summ, "no_kite_symbol": nomatch.to_dict("records")},
            default=str,
            indent=1,
        )
    )
    print(pd.DataFrame(summ).T.to_string())
    if len(nomatch):
        print(f"no Kite symbol for {len(nomatch)} contract-days")
    return 0


if __name__ == "__main__":
    sys.exit(main())
