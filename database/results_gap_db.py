"""Persistence for the ``results_gap`` strategy (issue #841).

Four additive tables in ``openalgo.db``; this module owns only these:

* ``results_gap_filings`` — every results filing by an F&O stock, one row per
  NSE ``seq_id``, with the prices the two rules looked at and what was decided.
* ``results_gap_trades``  — one row per signal. A signal that was not traded
  keeps a ``skipped`` row with the reason. ``(seq_id, rule)`` is unique, so a
  restart can never enter the same signal twice.
* ``results_gap_days``    — which steps ran today.
* ``results_gap_config``  — the single-row Settings form; NULL = code default.

``net_pnl_of_row`` over ``real_closed_rows`` is the one P&L definition (#552).
"""

from __future__ import annotations

import json
import os
from datetime import datetime

from sqlalchemy import (
    Column,
    DateTime,
    Float,
    Integer,
    String,
    Text,
    UniqueConstraint,
    create_engine,
)
from sqlalchemy.orm import declarative_base, scoped_session, sessionmaker
from sqlalchemy.pool import NullPool

from utils.logging import get_logger

logger = get_logger(__name__)

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///db/openalgo.db")
if "sqlite" in DATABASE_URL:
    engine = create_engine(
        DATABASE_URL, poolclass=NullPool, connect_args={"check_same_thread": False}
    )
else:
    engine = create_engine(DATABASE_URL, pool_size=10, max_overflow=20, pool_timeout=10)

db_session = scoped_session(sessionmaker(autocommit=False, autoflush=False, bind=engine))
Base = declarative_base()

REAL_FILL = "real"  # an order the book accepted; the only bucket that is summed
PAPER_FILL = "paper"  # the entry was refused
NONE_FILL = "none"  # no order was sent
# ``placing`` = the row is written but the order is not yet acknowledged.
HELD_STATUSES = ("placing", "placed", "open")


class ResultsGapFiling(Base):
    __tablename__ = "results_gap_filings"

    id = Column(Integer, primary_key=True)
    seq_id = Column(String(32), nullable=False, unique=True)
    symbol = Column(String(50), nullable=False, index=True)
    period_end = Column(String(10), nullable=False)
    announced_at = Column(DateTime, nullable=False)  # naive IST, as NSE gives it
    session_date = Column(String(10), nullable=True, index=True)  # NULL = not tradeable
    url = Column(String(300), nullable=True)
    ref_price = Column(Float, nullable=True)  # last stock price before the filing
    nifty_trend_pct = Column(Float, nullable=True)  # NIFTY over the previous 20 sessions
    price_0930 = Column(Float, nullable=True)
    move_pct = Column(Float, nullable=True)  # price_0930 against ref_price
    price_1030 = Column(Float, nullable=True)
    signal = Column(String(1), nullable=True)  # A | B
    note = Column(String(48), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class ResultsGapTrade(Base):
    __tablename__ = "results_gap_trades"
    __table_args__ = (UniqueConstraint("seq_id", "rule", name="uq_results_gap_signal"),)

    id = Column(Integer, primary_key=True)
    mode = Column(String(10), nullable=False)
    trade_date = Column(String(10), nullable=False, index=True)  # entry day, IST
    seq_id = Column(String(32), nullable=False)
    symbol = Column(String(50), nullable=False)
    rule = Column(String(1), nullable=False)  # A | B
    side = Column(String(5), nullable=False)  # LONG | SHORT, on the stock
    move_pct = Column(Float, nullable=True)
    stock_entry = Column(Float, nullable=True)  # stock price when the rule fired
    stock_exit = Column(Float, nullable=True)
    vehicle = Column(String(8), nullable=False)  # cash | futures | options
    instrument = Column(String(64), nullable=True)
    exchange = Column(String(8), nullable=True)
    product = Column(String(8), nullable=True)
    action = Column(String(4), nullable=True)  # entry order side
    strike = Column(Float, nullable=True)
    expiry = Column(String(12), nullable=True)
    lot_size = Column(Integer, nullable=True)
    quantity = Column(Integer, nullable=True)
    entry_quote = Column(Float, nullable=True)
    entry_bid = Column(Float, nullable=True)
    entry_ask = Column(Float, nullable=True)
    entry_oi_lots = Column(Float, nullable=True)
    entry_order_id = Column(String(64), nullable=True)
    entry_price = Column(Float, nullable=True)  # average_price from the order book
    entry_qty = Column(Integer, nullable=True)
    entry_at = Column(DateTime, nullable=True)  # naive UTC
    exit_date = Column(String(10), nullable=True)  # planned day-3 exit, IST
    exit_pending = Column(String(12), nullable=True)  # why an exit is still owed
    exit_order_id = Column(String(64), nullable=True)
    exit_order_date = Column(String(10), nullable=True)
    exit_quote = Column(Float, nullable=True)
    exit_price = Column(Float, nullable=True)
    exit_at = Column(DateTime, nullable=True)  # naive UTC
    exit_reason = Column(String(12), nullable=True)  # stop | day1_cut | day3 | late
    charges_inr = Column(Float, nullable=True)
    status = Column(String(12), nullable=False)
    fill = Column(String(8), nullable=False, default=REAL_FILL)
    reason = Column(String(48), nullable=True)
    error_message = Column(String(255), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class ResultsGapDay(Base):
    __tablename__ = "results_gap_days"

    trade_date = Column(String(10), primary_key=True)
    armed_at = Column(DateTime, nullable=True)
    rule_a_at = Column(DateTime, nullable=True)
    rule_b_at = Column(DateTime, nullable=True)
    note = Column(String(120), nullable=True)
    summary_json = Column(Text, nullable=True)


class ResultsGapConfig(Base):
    __tablename__ = "results_gap_config"

    id = Column(Integer, primary_key=True)
    vehicle = Column(String(8), nullable=True)
    max_open = Column(Integer, nullable=True)
    lots = Column(Integer, nullable=True)
    cash_per_trade_inr = Column(Float, nullable=True)
    itm_steps = Column(Integer, nullable=True)
    min_oi_lots = Column(Integer, nullable=True)
    rule_a_gap_pct = Column(Float, nullable=True)
    rule_b_gap_pct = Column(Float, nullable=True)
    day1_cut_pct = Column(Float, nullable=True)
    stop_pct = Column(Float, nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    updated_by = Column(String(64), nullable=True)


def init_db() -> None:
    Base.metadata.create_all(bind=engine)


def _read(fn):
    """Reads raise: a failed read must never look like "nothing is held"."""
    try:
        return fn()
    finally:
        db_session.remove()


def _write(fn, label: str):
    """Run ``fn`` in one commit. Returns its result, or None after logging a failure."""
    try:
        out = fn()
        db_session.commit()
        return out
    except Exception:
        logger.exception("results_gap: %s failed", label)
        db_session.rollback()
        return None
    finally:
        db_session.remove()


# ---- filings ---------------------------------------------------------------
def add_filings(rows: list[dict]) -> int:
    """Insert filings not stored yet. Returns how many were new."""

    def _go():
        have = {s for (s,) in db_session.query(ResultsGapFiling.seq_id)}
        new = [r for r in rows if r["seq_id"] not in have]
        db_session.add_all([ResultsGapFiling(**r) for r in new])
        return len(new)

    return _write(_go, "add_filings") or 0


def update_filing(row_id: int, **fields) -> bool:
    def _go():
        return db_session.query(ResultsGapFiling).filter_by(id=row_id).update(fields) == 1

    return bool(_write(_go, "update_filing"))


def filings(session_date: str | None = None, limit: int = 60) -> list:
    def _go():
        q = db_session.query(ResultsGapFiling)
        if session_date:
            q = q.filter_by(session_date=session_date)
        return q.order_by(ResultsGapFiling.announced_at.desc()).limit(limit).all()

    return _read(_go)


def first_filing_ids() -> dict[tuple[str, str], str]:
    """``(symbol, quarter) -> seq_id`` of the earliest filing. Later ones are re-files."""

    def _go():
        out: dict[tuple[str, str], str] = {}
        q = db_session.query(ResultsGapFiling).order_by(
            ResultsGapFiling.announced_at, ResultsGapFiling.id
        )
        for f in q:
            out.setdefault((f.symbol, f.period_end), f.seq_id)
        return out

    return _read(_go)


# ---- trades ----------------------------------------------------------------
def record_trade(**fields) -> int | None:
    """Insert a signal row. None when it already exists or cannot be written, and
    then no order may be sent."""

    def _go():
        row = ResultsGapTrade(**fields)
        db_session.add(row)
        db_session.flush()
        return row.id

    return _write(_go, "record_trade")


def update_trade(row_id: int, **fields) -> bool:
    def _go():
        fields.setdefault("updated_at", datetime.utcnow())
        return db_session.query(ResultsGapTrade).filter_by(id=row_id).update(fields) == 1

    return bool(_write(_go, "update_trade"))


def held_trades() -> list:
    """REAL rows of any date that hold, or may hold, a position."""
    return _read(
        lambda: (
            db_session.query(ResultsGapTrade)
            .filter(ResultsGapTrade.fill == REAL_FILL, ResultsGapTrade.status.in_(HELD_STATUSES))
            .order_by(ResultsGapTrade.id)
            .all()
        )
    )


def recent_trades(limit: int = 50) -> list:
    return _read(
        lambda: (
            db_session.query(ResultsGapTrade)
            .order_by(ResultsGapTrade.trade_date.desc(), ResultsGapTrade.id.desc())
            .limit(limit)
            .all()
        )
    )


def real_closed_rows(mode: str | None = None) -> list:
    """Every closed REAL trade: the only row set a P&L consumer may sum."""

    def _go():
        q = db_session.query(ResultsGapTrade).filter(
            ResultsGapTrade.status == "closed",
            ResultsGapTrade.fill == REAL_FILL,
            ResultsGapTrade.entry_price.isnot(None),
            ResultsGapTrade.exit_price.isnot(None),
        )
        if mode:
            q = q.filter(ResultsGapTrade.mode == mode)
        return q.order_by(ResultsGapTrade.exit_at, ResultsGapTrade.id).all()

    return _read(_go)


def net_pnl_of_row(row) -> float | None:
    """A closed trade's P&L after charges. None for anything not closed, never 0."""
    if row.fill != REAL_FILL or row.status != "closed":
        return None
    if row.entry_price is None or row.exit_price is None:
        return None
    qty = row.entry_qty if row.entry_qty is not None else row.quantity
    direction = 1 if row.action == "BUY" else -1
    gross = (row.exit_price - row.entry_price) * qty * direction
    return round(gross - (row.charges_inr or 0.0), 2)


def _to_dict(row) -> dict:
    out = {c.name: getattr(row, c.name) for c in row.__table__.columns}
    return {k: v.isoformat() if isinstance(v, datetime) else v for k, v in out.items()}


def trade_to_dict(row) -> dict:
    net = net_pnl_of_row(row)
    gross = None if net is None else round(net + (row.charges_inr or 0.0), 2)
    return {**_to_dict(row), "gross_pnl": gross, "net_pnl": net}


filing_to_dict = _to_dict


# ---- days ------------------------------------------------------------------
def get_day(trade_date: str):
    return _read(lambda: db_session.get(ResultsGapDay, trade_date))


def update_day(trade_date: str, **fields) -> bool:
    def _go():
        db_session.merge(ResultsGapDay(trade_date=trade_date, **fields))
        return True

    return bool(_write(_go, "update_day"))


def day_to_dict(row) -> dict | None:
    if row is None:
        return None
    out = _to_dict(row)
    raw = out.pop("summary_json")
    out["summary"] = json.loads(raw) if raw else None
    return out


# ---- config ----------------------------------------------------------------
CONFIG_FIELDS = tuple(
    c.name
    for c in ResultsGapConfig.__table__.columns
    if c.name not in ("id", "updated_at", "updated_by")
)


def get_config() -> dict | None:
    row = _read(lambda: db_session.get(ResultsGapConfig, 1))
    return _to_dict(row) if row else None


def save_config(values: dict, updated_by: str = "ui") -> dict | None:
    """Store the given fields; None clears a field back to its default."""

    def _go():
        row = db_session.get(ResultsGapConfig, 1)
        if row is None:
            row = ResultsGapConfig(id=1)
            db_session.add(row)
        for k in CONFIG_FIELDS:
            if k in values:
                setattr(row, k, values[k])
        row.updated_by = updated_by
        row.updated_at = datetime.utcnow()
        return True

    return get_config() if _write(_go, "save_config") else None
