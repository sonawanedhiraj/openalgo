"""Backfill expired-option bars from Dhan into options_history.duckdb (issue #796).

Not wired into the app. Run it by hand; it owns ``db/options_history.duckdb``
for the duration of the run (the Flask app never opens that file).

    uv run python -m services.options_history_backfill \\
        --underlyings NIFTY --strikes 10 --from 2021-12-20 --to 2026-12-17 --dry-run

Every call is recorded in ``options_fetch_log`` (ok / empty / error), so a run
can be stopped at any point and re-run: done windows are skipped and ``error``
windows are retried. The run stops cleanly, with a summary, when the token
expires, the subscription is missing, or the daily call cap is reached.
"""

from __future__ import annotations

import argparse
import io
import os
import sys
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

import pandas as pd

from utils.logging import get_logger

logger = get_logger(__name__)

SCRIP_MASTER_URL = "https://images.dhan.co/api-data/api-scrip-master.csv"

# Indices with options on Dhan and the exchange segment their options trade on.
INDEX_SEGMENT = {
    "NIFTY": "NSE_FNO",
    "BANKNIFTY": "NSE_FNO",
    "FINNIFTY": "NSE_FNO",
    "MIDCPNIFTY": "NSE_FNO",
    "NIFTYNXT50": "NSE_FNO",
    "SENSEX": "BSE_FNO",
    "BANKEX": "BSE_FNO",
    "SENSEX50": "BSE_FNO",
}
# ATM±N limits documented by Dhan and confirmed by the probe (stock ATM+4 → empty).
MAX_STRIKES_INDEX = 10
MAX_STRIKES_STOCK = 3
# Consecutive transient failures after which the run stops instead of
# filling the log with errors (e.g. Dhan is down).
MAX_CONSECUTIVE_TRANSIENT = 10


# --------------------------------------------------------------------------- #
# Windows
# --------------------------------------------------------------------------- #
def build_windows(
    start: date, end: date, is_trading_day: Callable[[date], bool]
) -> list[tuple[date, date]]:
    """Trading days in [start, end] grouped into ≤2-calendar-day API windows.

    A day is paired with the NEXT calendar day when both trade (Mon–Tue,
    Wed–Thu); otherwise it is a 1-day window. Non-trading days are never
    requested.
    """
    out: list[tuple[date, date]] = []
    d = start
    while d <= end:
        if not is_trading_day(d):
            d += timedelta(days=1)
            continue
        nxt = d + timedelta(days=1)
        if nxt <= end and is_trading_day(nxt):
            out.append((d, nxt))
            d = nxt + timedelta(days=1)
        else:
            out.append((d, d))
            d = nxt
    return out


def _default_is_trading_day(d: date) -> bool:
    try:
        from services.data_freshness_service import is_trading_day

        return bool(is_trading_day(d))
    except Exception:  # noqa: BLE001 - calendar unavailable: weekdays, holidays log as empty
        return d.weekday() < 5


# --------------------------------------------------------------------------- #
# Underlying ids
# --------------------------------------------------------------------------- #
def parse_scrip_master(csv_text: str, symbols: Iterable[str]) -> list[dict]:
    """Underlying security ids for ``symbols`` from Dhan's scrip master CSV.

    Indices come from the exchange's index rows (segment ``I``); stocks from
    the NSE equity row (segment ``E``, series ``EQ``). The option rows are not
    needed: Dhan's rolling endpoint takes the UNDERLYING id.
    """
    cols = [
        "SEM_EXM_EXCH_ID",
        "SEM_SEGMENT",
        "SEM_SMST_SECURITY_ID",
        "SEM_INSTRUMENT_NAME",
        "SEM_TRADING_SYMBOL",
        "SEM_SERIES",
    ]
    df = pd.read_csv(io.StringIO(csv_text), usecols=cols, dtype=str, low_memory=False)
    out = []
    for sym in symbols:
        sym = sym.strip().upper()
        if sym in INDEX_SEGMENT:
            exch = "BSE" if INDEX_SEGMENT[sym] == "BSE_FNO" else "NSE"
            hit = df[
                (df.SEM_EXM_EXCH_ID == exch)
                & (df.SEM_SEGMENT == "I")
                & (df.SEM_TRADING_SYMBOL == sym)
            ]
            seg, instrument = INDEX_SEGMENT[sym], "OPTIDX"
        else:
            hit = df[
                (df.SEM_EXM_EXCH_ID == "NSE")
                & (df.SEM_SEGMENT == "E")
                & (df.SEM_SERIES == "EQ")
                & (df.SEM_TRADING_SYMBOL == sym)
            ]
            seg, instrument = "NSE_FNO", "OPTSTK"
        if len(hit) != 1:
            logger.warning("scrip master: %d rows for %s; skipped", len(hit), sym)
            continue
        out.append(
            {
                "symbol": sym,
                "exchange_segment": seg,
                "instrument": instrument,
                "security_id": str(hit.iloc[0].SEM_SMST_SECURITY_ID),
            }
        )
    return out


def download_scrip_master() -> str:
    import httpx

    resp = httpx.get(SCRIP_MASTER_URL, timeout=120)
    resp.raise_for_status()
    return resp.text


def ensure_underlyings(symbols: list[str], refresh: bool = False) -> dict[str, dict]:
    """Return {symbol: row} for every symbol, downloading the master if needed."""
    from database import options_history_db as ohdb

    rows: dict[str, dict] = {}
    missing = []
    for s in symbols:
        seg = INDEX_SEGMENT.get(s, "NSE_FNO")
        row = None if refresh else ohdb.get_underlying(s, seg)
        if row:
            rows[s] = row
        else:
            missing.append(s)
    if missing:
        found = parse_scrip_master(download_scrip_master(), missing)
        ohdb.upsert_underlyings(found)
        for r in found:
            rows[r["symbol"]] = r
    return rows


# --------------------------------------------------------------------------- #
# Run
# --------------------------------------------------------------------------- #
@dataclass
class RunSummary:
    planned: int = 0
    ok: int = 0
    empty: int = 0
    errors: int = 0
    bars: int = 0
    stopped: str | None = None
    by_underlying: dict = field(default_factory=dict)

    def line(self) -> str:
        s = (
            f"planned={self.planned} ok={self.ok} empty={self.empty} errors={self.errors} "
            f"bars={self.bars}"
        )
        return s + (f" STOPPED: {self.stopped}" if self.stopped else "")


def _offsets(n: int) -> list[int]:
    # nearest-ATM first so a partial run has the most useful strikes
    return sorted(range(-n, n + 1), key=lambda o: (abs(o), o))


def plan(
    *,
    underlyings: dict[str, dict],
    expiry_flag_for: Callable[[dict], str],
    codes: list[int],
    strikes: int,
    sides: list[str],
    interval: str,
    windows: list[tuple[date, date]],
) -> list[dict]:
    """Every (underlying, code, offset, side, window) not yet ok/empty, date-major."""
    from database import options_history_db as ohdb

    work = []
    for sym, u in underlyings.items():
        flag = expiry_flag_for(u)
        n = strikes
        cap = MAX_STRIKES_INDEX if u["instrument"] == "OPTIDX" else MAX_STRIKES_STOCK
        if n > cap:
            logger.warning("%s: --strikes %d above Dhan's ±%d; using %d", sym, n, cap, cap)
            n = cap
        for code in codes:
            for p in ohdb.pending_windows(
                underlying=sym,
                expiry_flag=flag,
                expiry_code=code,
                strike_offsets=_offsets(n),
                option_types=sides,
                interval=interval,
                windows=windows,
            ):
                work.append(
                    {**p, "underlying": sym, "u": u, "expiry_flag": flag, "expiry_code": code}
                )
    order = {o: i for i, o in enumerate(_offsets(MAX_STRIKES_INDEX))}
    work.sort(
        key=lambda w: (
            w["from_date"],
            w["underlying"],
            w["expiry_code"],
            order[w["strike_offset"]],
            w["option_type"],
        )
    )
    return work


def execute(work: list[dict], client, interval: str, progress_every: int = 200) -> RunSummary:
    from database import options_history_db as ohdb
    from services.dhan_options_client import (
        DailyCapReached,
        DhanAuthError,
        DhanRequestError,
        DhanSubscriptionError,
        DhanTransientError,
    )

    summary = RunSummary(planned=len(work))
    consecutive_transient = 0
    t0 = time.monotonic()
    for i, w in enumerate(work, 1):
        u = w["u"]
        coord = {
            "underlying": w["underlying"],
            "expiry_flag": w["expiry_flag"],
            "expiry_code": w["expiry_code"],
            "strike_offset": w["strike_offset"],
            "option_type": w["option_type"],
            "interval": interval,
            "from_date": w["from_date"],
            "to_date": w["to_date"],
        }
        try:
            client.check_token()
            body = client.fetch_rolling(
                security_id=u["security_id"],
                exchange_segment=u["exchange_segment"],
                instrument=u["instrument"],
                expiry_flag=w["expiry_flag"],
                expiry_code=w["expiry_code"],
                strike=ohdb.strike_offset_label(w["strike_offset"]),
                option_type=w["option_type"],
                interval=interval,
                from_date=w["from_date"],
                to_date=w["to_date"],
            )
        except (DhanAuthError, DhanSubscriptionError, DailyCapReached) as exc:
            summary.stopped = str(exc)
            break
        except (DhanRequestError, DhanTransientError) as exc:
            ohdb.record_fetch(
                **coord, status=ohdb.FETCH_ERROR, error=f"{exc.code or ''} {exc}"[:500]
            )
            summary.errors += 1
            if isinstance(exc, DhanTransientError):
                consecutive_transient += 1
                if consecutive_transient >= MAX_CONSECUTIVE_TRANSIENT:
                    summary.stopped = (
                        f"{consecutive_transient} consecutive transient failures: {exc}"
                    )
                    break
            continue
        consecutive_transient = 0
        try:
            df = ohdb.rolling_payload_to_frame(
                body,
                underlying=w["underlying"],
                exchange_segment=u["exchange_segment"],
                instrument=u["instrument"],
                expiry_flag=w["expiry_flag"],
                expiry_code=w["expiry_code"],
                strike_offset=w["strike_offset"],
                option_type=w["option_type"],
                interval=interval,
            )
        except ValueError as exc:  # ragged payload: never store misaligned bars
            logger.exception("bad payload %s", coord)
            ohdb.record_fetch(**coord, status=ohdb.FETCH_ERROR, error=str(exc)[:500])
            summary.errors += 1
            continue
        if df.empty:
            ohdb.record_fetch(**coord, status=ohdb.FETCH_EMPTY)
            summary.empty += 1
        else:
            n = ohdb.upsert_options_ohlcv(df)
            ohdb.record_fetch(**coord, status=ohdb.FETCH_OK, rows=n)
            summary.ok += 1
            summary.bars += n
            summary.by_underlying[w["underlying"]] = (
                summary.by_underlying.get(w["underlying"], 0) + n
            )
        if i % progress_every == 0:
            rate = i / max(time.monotonic() - t0, 1e-6)
            eta = (len(work) - i) / rate / 60 if rate else 0
            print(
                f"  {i}/{len(work)} {w['from_date']} ({summary.line()}) ~{eta:.0f} min left",
                flush=True,
            )
    return summary


def calls_logged_today() -> int:
    """Fetch-log rows written today: the starting count for the daily cap."""
    from database import options_history_db as ohdb

    with ohdb.get_connection() as conn:
        return conn.execute(
            "SELECT count(*) FROM options_fetch_log WHERE CAST(fetched_at AS DATE) = current_date"
        ).fetchone()[0]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument(
        "--underlyings", required=True, help="comma list, e.g. NIFTY,BANKNIFTY,RELIANCE"
    )
    ap.add_argument("--from", dest="start", required=True, type=date.fromisoformat)
    ap.add_argument("--to", dest="end", required=True, type=date.fromisoformat)
    ap.add_argument(
        "--strikes", type=int, default=3, help="fetch ATM-N..ATM+N (index ≤10, stock ≤3)"
    )
    ap.add_argument(
        "--flag", choices=["WEEK", "MONTH"], help="default: WEEK for NIFTY/SENSEX, MONTH otherwise"
    )
    ap.add_argument("--codes", default="1", help="expiry codes: 1 near, 2 next, 3 far")
    ap.add_argument("--sides", default="CE,PE")
    ap.add_argument("--interval", default="1", choices=["1", "5", "15", "25", "60"])
    ap.add_argument("--rate", type=float, default=4.0, help="requests/second (Dhan allows 5)")
    ap.add_argument("--daily-cap", type=int, default=90_000)
    ap.add_argument(
        "--db",
        help="DuckDB path (default OPTIONS_HISTORY_DATABASE_PATH or db/options_history.duckdb)",
    )
    ap.add_argument("--refresh-underlyings", action="store_true")
    ap.add_argument("--dry-run", action="store_true", help="print the plan and ETA; no API calls")
    a = ap.parse_args(argv)

    if a.db:
        os.environ["OPTIONS_HISTORY_DATABASE_PATH"] = a.db
    from dotenv import load_dotenv

    load_dotenv()
    from database import options_history_db as ohdb

    ohdb.init_database()
    symbols = [s.strip().upper() for s in a.underlyings.split(",") if s.strip()]
    sides = [s.strip().upper() for s in a.sides.split(",")]
    codes = [int(c) for c in a.codes.split(",")]
    weekly = {"NIFTY", "SENSEX"}  # weekly-expiry indices as of 2026

    def flag_for(u: dict) -> str:
        return a.flag or ("WEEK" if u["symbol"] in weekly else "MONTH")

    unders = ensure_underlyings(symbols, refresh=a.refresh_underlyings)
    unknown = [s for s in symbols if s not in unders]
    if unknown:
        print(f"no Dhan security id for: {', '.join(unknown)} (skipped)")
    windows = build_windows(a.start, a.end, _default_is_trading_day)
    work = plan(
        underlyings=unders,
        expiry_flag_for=flag_for,
        codes=codes,
        strikes=a.strikes,
        sides=sides,
        interval=a.interval,
        windows=windows,
    )
    print(
        f"db={ohdb.get_db_path()}\nwindows={len(windows)} calls_to_make={len(work)} "
        f"~{len(work) / a.rate / 3600:.1f} h at {a.rate}/s; daily cap {a.daily_cap}"
    )
    if a.dry_run or not work:
        return 0

    from services import dhan_token_service
    from services.dhan_options_client import DhanAuthError, DhanOptionsClient

    dhan_token_service.init_tables()
    try:
        client = DhanOptionsClient(
            dhan_token_service.get_access_token(),
            rate_per_sec=a.rate,
            daily_cap=a.daily_cap,
            calls_already_today=calls_logged_today(),
            # Without a saved login there is nothing to refresh with: keep Dhan's own error.
            token_provider=dhan_token_service.get_access_token
            if dhan_token_service.is_configured()
            else None,
        )
        client.check_token()
    except DhanAuthError as exc:
        print(f"STOP: {exc}")
        return 2
    print(
        f"token valid until {client.expires_at:%Y-%m-%d %H:%M}; starting at {datetime.now():%H:%M:%S}"
    )
    summary = execute(work, client, a.interval)
    print(summary.line())
    print(ohdb.get_stats())
    return 2 if summary.stopped else 0


if __name__ == "__main__":
    sys.exit(main())
