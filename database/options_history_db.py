"""Options-history DuckDB (issue #794).

Historical **expired** option bars from Dhan's ``POST /v2/charts/rollingoption``,
kept in their own file (``db/options_history.duckdb``) and never in
``historify.duckdb``:

* historify feeds the live scanner and every strategy's daily gates; a
  multi-week backfill must not share its file (it was corrupted 2026-12-12);
* DuckDB allows one read-write process per file, and the app holds historify
  open for the whole session; a separate file lets a standalone backfill CLI
  own this one;
* the data is keyed ATM-relative, not by tradable symbol (see below).

Data model, from the 2026-12-18 live probe
(``docs/design/dhan_options_history_plan.md``):

* Dhan re-evaluates ATM **every minute**, so one fetched series (e.g. "ATM+3")
  is a mixture of contracts. ``strike_offset`` is only the *fetch coordinate*;
  the absolute ``strike`` on each bar is the contract key.
  :func:`get_contract_series` pivots every stored offset onto one strike.
* Untraded minutes are padded (volume 0, flat at the prior close). They are
  stored as-is and the reader exposes ``traded = volume > 0``. A padded bar is
  not a price anyone could trade at.
* Timestamps arrive as epoch seconds (UTC) and are stored as **naive IST**.
* A weekend or an out-of-range offset returns HTTP 200 with empty arrays.
  :func:`record_fetch` logs that as ``empty``, kept apart from ``ok`` and
  ``error``, so resume skips it without mistaking it for data.

Nothing in the app imports this module in phase 1; only the backfill CLI
(phase 2) and research code open the file.
"""

from __future__ import annotations

import functools
import os
import threading
from contextlib import contextmanager
from datetime import date, datetime
from typing import Any

import pandas as pd

from utils.logging import get_logger

logger = get_logger(__name__)

DEFAULT_DB_PATH = "db/options_history.duckdb"

FETCH_OK = "ok"
FETCH_EMPTY = "empty"
FETCH_ERROR = "error"
FETCH_STATUSES = (FETCH_OK, FETCH_EMPTY, FETCH_ERROR)
# A window in one of these states is never fetched again by resume.
FETCH_DONE = (FETCH_OK, FETCH_EMPTY)

OPTION_TYPES = ("CE", "PE")
_DHAN_SIDE = {"CE": "ce", "PE": "pe"}

# Columns of ``options_ohlcv`` in insert order.
OHLCV_COLUMNS = [
    "underlying",
    "exchange_segment",
    "instrument",
    "expiry_flag",
    "expiry_code",
    "expiry_date",
    "strike_offset",
    "option_type",
    "interval",
    "ts",
    "strike",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "oi",
    "iv",
    "spot",
    "fetched_at",
]

_write_lock = threading.RLock()


def _synchronized_write(func):
    """Serialize writes (same reason as historify: Windows file locking)."""

    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        with _write_lock:
            return func(*args, **kwargs)

    return wrapper


def get_db_path() -> str:
    """Absolute path of the DuckDB file, read from the environment at call time.

    Read per call rather than at import so a path redirect (``test/conftest.py``)
    can never be bypassed by import order.
    """
    path = os.getenv("OPTIONS_HISTORY_DATABASE_PATH", DEFAULT_DB_PATH)
    if os.path.isabs(path):
        return path
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base_dir, path)


# One writeable connection per process, cursors per call: the historify #191
# pattern. One config per process makes DuckDB's "different configuration"
# error impossible.
_shared_conn: Any = None
_shared_path: str | None = None
_shared_conn_lock = threading.Lock()


def _get_shared_conn():
    global _shared_conn, _shared_path
    if _shared_conn is None:
        with _shared_conn_lock:
            if _shared_conn is None:
                import duckdb

                path = get_db_path()
                os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
                _shared_conn = duckdb.connect(path)
                _shared_path = path
                logger.info("options_history DuckDB opened: path=%s", path)
    return _shared_conn


def _reset_for_tests() -> None:
    """Close the cached connection so the next call re-reads the env path."""
    global _shared_conn, _shared_path
    with _shared_conn_lock:
        if _shared_conn is not None:
            try:
                _shared_conn.close()
            except Exception:  # noqa: BLE001 - best-effort cleanup
                pass
        _shared_conn = None
        _shared_path = None


@contextmanager
def get_connection():
    """Yield a cursor on the per-process shared connection."""
    cursor = _get_shared_conn().cursor()
    try:
        yield cursor
    finally:
        try:
            cursor.close()
        except Exception:  # noqa: BLE001 - best-effort cleanup
            pass


@_synchronized_write
def init_database() -> None:
    """Create the tables (idempotent)."""
    with get_connection() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS options_ohlcv (
                underlying       VARCHAR  NOT NULL,
                exchange_segment VARCHAR  NOT NULL,
                instrument       VARCHAR  NOT NULL,
                expiry_flag      VARCHAR  NOT NULL,
                expiry_code      TINYINT  NOT NULL,
                expiry_date      DATE,
                strike_offset    SMALLINT NOT NULL,
                option_type      VARCHAR  NOT NULL,
                interval         VARCHAR  NOT NULL,
                ts               TIMESTAMP NOT NULL,
                strike           DOUBLE,
                open             DOUBLE,
                high             DOUBLE,
                low              DOUBLE,
                close            DOUBLE,
                volume           BIGINT,
                oi               BIGINT,
                iv               DOUBLE,
                spot             DOUBLE,
                fetched_at       TIMESTAMP,
                PRIMARY KEY (underlying, expiry_flag, expiry_code, strike_offset,
                             option_type, interval, ts)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS options_fetch_log (
                underlying     VARCHAR  NOT NULL,
                expiry_flag    VARCHAR  NOT NULL,
                expiry_code    TINYINT  NOT NULL,
                strike_offset  SMALLINT NOT NULL,
                option_type    VARCHAR  NOT NULL,
                interval       VARCHAR  NOT NULL,
                from_date      DATE     NOT NULL,
                to_date        DATE     NOT NULL,
                status         VARCHAR  NOT NULL,
                rows           INTEGER,
                error          VARCHAR,
                fetched_at     TIMESTAMP,
                PRIMARY KEY (underlying, expiry_flag, expiry_code, strike_offset,
                             option_type, interval, from_date)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS dhan_underlyings (
                symbol           VARCHAR NOT NULL,
                exchange_segment VARCHAR NOT NULL,
                instrument       VARCHAR NOT NULL,
                security_id      VARCHAR NOT NULL,
                refreshed_at     TIMESTAMP,
                PRIMARY KEY (symbol, exchange_segment)
            )
            """
        )


# --------------------------------------------------------------------------- #
# Pure transforms
# --------------------------------------------------------------------------- #
def strike_offset_label(offset: int) -> str:
    """Dhan's ``strike`` request value for an integer offset (0 -> ``"ATM"``)."""
    if offset == 0:
        return "ATM"
    return f"ATM{offset:+d}"


def epoch_to_ist(ts: pd.Series | list) -> pd.Series:
    """Epoch seconds (UTC) -> naive IST timestamps."""
    s = pd.to_datetime(pd.Series(ts, dtype="int64"), unit="s", utc=True)
    return s.dt.tz_convert("Asia/Kolkata").dt.tz_localize(None)


def rolling_payload_to_frame(
    payload: dict | None,
    *,
    underlying: str,
    exchange_segment: str,
    instrument: str,
    expiry_flag: str,
    expiry_code: int,
    strike_offset: int,
    option_type: str,
    interval: str,
    fetched_at: datetime | None = None,
) -> pd.DataFrame:
    """Turn one side (``data.ce`` / ``data.pe``) of a Dhan response into rows.

    Accepts either the side dict itself or the whole ``{"data": {...}}``
    response. Returns an empty frame (with the right columns) for a ``None``
    side or empty arrays: the caller logs that as ``FETCH_EMPTY``.
    Raises ``ValueError`` if the arrays disagree in length, because a ragged
    payload stored silently would shift every value against its timestamp.
    """
    if option_type not in OPTION_TYPES:
        raise ValueError(f"option_type must be CE or PE, got {option_type!r}")
    side = payload
    if isinstance(payload, dict) and "data" in payload:
        side = (payload.get("data") or {}).get(_DHAN_SIDE[option_type])
    if not side or not side.get("timestamp"):
        return pd.DataFrame(columns=OHLCV_COLUMNS)

    n = len(side["timestamp"])
    fields = ["open", "high", "low", "close", "volume", "oi", "iv", "spot", "strike"]
    for f in fields:
        vals = side.get(f)
        if vals is not None and len(vals) != n:
            raise ValueError(f"ragged Dhan payload: {f} has {len(vals)} values, timestamp has {n}")

    df = pd.DataFrame({f: side.get(f) if side.get(f) is not None else [None] * n for f in fields})
    df["ts"] = epoch_to_ist(side["timestamp"]).values
    df["underlying"] = underlying
    df["exchange_segment"] = exchange_segment
    df["instrument"] = instrument
    df["expiry_flag"] = expiry_flag
    df["expiry_code"] = int(expiry_code)
    df["expiry_date"] = None
    df["strike_offset"] = int(strike_offset)
    df["option_type"] = option_type
    df["interval"] = str(interval)
    df["fetched_at"] = fetched_at or datetime.now()
    return df[OHLCV_COLUMNS]


# --------------------------------------------------------------------------- #
# Writes
# --------------------------------------------------------------------------- #
@_synchronized_write
def upsert_options_ohlcv(df: pd.DataFrame) -> int:
    """Insert or replace bars. Idempotent on the primary key. Returns row count."""
    if df is None or df.empty:
        return 0
    missing = [c for c in OHLCV_COLUMNS if c not in df.columns]
    if missing:
        raise ValueError(f"options_ohlcv frame missing columns: {missing}")
    frame = df[OHLCV_COLUMNS]
    cols = ", ".join(OHLCV_COLUMNS)
    with get_connection() as conn:
        conn.register("_opt_rows", frame)
        try:
            conn.execute(
                f"INSERT OR REPLACE INTO options_ohlcv ({cols}) SELECT {cols} FROM _opt_rows"
            )  # noqa: S608 - fixed column list
        finally:
            conn.unregister("_opt_rows")
    return len(frame)


@_synchronized_write
def record_fetch(
    *,
    underlying: str,
    expiry_flag: str,
    expiry_code: int,
    strike_offset: int,
    option_type: str,
    interval: str,
    from_date: date,
    to_date: date,
    status: str,
    rows: int = 0,
    error: str | None = None,
) -> None:
    """Record the outcome of one API call (one window). Re-recording overwrites."""
    if status not in FETCH_STATUSES:
        raise ValueError(f"status must be one of {FETCH_STATUSES}, got {status!r}")
    with get_connection() as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO options_fetch_log
            (underlying, expiry_flag, expiry_code, strike_offset, option_type, interval,
             from_date, to_date, status, rows, error, fetched_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                underlying,
                expiry_flag,
                int(expiry_code),
                int(strike_offset),
                option_type,
                str(interval),
                from_date,
                to_date,
                status,
                int(rows),
                error,
                datetime.now(),
            ],
        )


@_synchronized_write
def upsert_underlyings(rows: list[dict]) -> int:
    """Store Dhan underlying security ids (``symbol, exchange_segment, instrument,
    security_id``). Never touches ``SymToken``: that table is the primary
    broker's master contract."""
    if not rows:
        return 0
    now = datetime.now()
    with get_connection() as conn:
        conn.executemany(
            """
            INSERT OR REPLACE INTO dhan_underlyings
            (symbol, exchange_segment, instrument, security_id, refreshed_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            [
                [r["symbol"], r["exchange_segment"], r["instrument"], str(r["security_id"]), now]
                for r in rows
            ],
        )
    return len(rows)


# --------------------------------------------------------------------------- #
# Reads
# --------------------------------------------------------------------------- #
def get_underlying(symbol: str, exchange_segment: str = "NSE_FNO") -> dict | None:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT symbol, exchange_segment, instrument, security_id FROM dhan_underlyings "
            "WHERE symbol = ? AND exchange_segment = ?",
            [symbol, exchange_segment],
        ).fetchone()
    if not row:
        return None
    return dict(zip(["symbol", "exchange_segment", "instrument", "security_id"], row, strict=True))


def pending_windows(
    *,
    underlying: str,
    expiry_flag: str,
    expiry_code: int,
    strike_offsets: list[int],
    option_types: list[str],
    interval: str,
    windows: list[tuple[date, date]],
) -> list[dict]:
    """Every (offset, side, window) not already ``ok``/``empty`` in the fetch log.

    ``error`` windows come back, so a resumed run retries them.
    """
    with get_connection() as conn:
        done = conn.execute(
            """
            SELECT strike_offset, option_type, from_date FROM options_fetch_log
            WHERE underlying = ? AND expiry_flag = ? AND expiry_code = ? AND interval = ?
              AND status IN (?, ?)
            """,
            [underlying, expiry_flag, int(expiry_code), str(interval), *FETCH_DONE],
        ).fetchall()
    done_keys = {(int(o), t, d) for o, t, d in done}
    out = []
    for off in strike_offsets:
        for side in option_types:
            for frm, to in windows:
                if (int(off), side, frm) not in done_keys:
                    out.append(
                        {
                            "strike_offset": int(off),
                            "option_type": side,
                            "from_date": frm,
                            "to_date": to,
                        }
                    )
    return out


def get_contract_series(
    *,
    underlying: str,
    expiry_flag: str,
    expiry_code: int,
    strike: float,
    option_type: str,
    interval: str = "1",
    start: datetime | date | None = None,
    end: datetime | date | None = None,
) -> pd.DataFrame:
    """Bars of ONE contract (absolute strike), assembled across every stored offset.

    One row per timestamp. If two offsets carry the same strike at the same
    minute (overlapping fetches), the row from the offset nearest ATM wins.
    A minute with no row is MISSING: the contract was outside the fetched band.
    Do not read it as zero. ``traded`` is False on padded zero-volume bars.
    """
    sql = """
        SELECT ts, strike, open, high, low, close, volume, oi, iv, spot, strike_offset,
               COALESCE(volume, 0) > 0 AS traded
        FROM (
            SELECT *, row_number() OVER (PARTITION BY ts ORDER BY abs(strike_offset)) AS rn
            FROM options_ohlcv
            WHERE underlying = ? AND expiry_flag = ? AND expiry_code = ? AND strike = ?
              AND option_type = ? AND interval = ?
              {range}
        ) WHERE rn = 1
        ORDER BY ts
    """
    params: list[Any] = [
        underlying,
        expiry_flag,
        int(expiry_code),
        float(strike),
        option_type,
        str(interval),
    ]
    clauses = []
    if start is not None:
        clauses.append("AND ts >= ?")
        params.append(pd.Timestamp(start).to_pydatetime())
    if end is not None:
        clauses.append("AND ts <= ?")
        params.append(pd.Timestamp(end).to_pydatetime())
    with get_connection() as conn:
        return conn.execute(sql.format(range=" ".join(clauses)), params).fetchdf()


def get_stats() -> dict:
    """Row counts and coverage, for a CLI summary."""
    with get_connection() as conn:
        bars = conn.execute(
            "SELECT count(*), min(ts), max(ts), count(DISTINCT underlying) FROM options_ohlcv"
        ).fetchone()
        log = conn.execute(
            "SELECT status, count(*) FROM options_fetch_log GROUP BY status"
        ).fetchall()
    return {
        "bars": bars[0],
        "first_ts": bars[1],
        "last_ts": bars[2],
        "underlyings": bars[3],
        "fetch_log": dict(log),
    }
