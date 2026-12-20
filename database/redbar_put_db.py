"""Persistence for the ``redbar_put`` strategy (Red Bar S1 short via ITM puts).

Three additive tables in the main database (``openalgo.db``). This module owns
ONLY these tables and touches nothing else:

* ``redbar_config`` — the single-row (id=1) UI-editable config. NULL fields fall
  through to the ``REDBAR_*`` env seed, then the code default.
* ``redbar_days``   — one row per trade date: the 09:20 day verdict (share of the
  F&O universe whose first 5-minute candle was red, the NIFTY oversold reading,
  the month's real net before the day, why the day did not trade), the
  effective config the day ran with and the EOD summary.
* ``redbar_trades`` — one row per SIGNAL (traded or not). A traded row is one
  ITM put bought on a stock breakdown and sold on the stock's stop / target /
  breakeven / 15:14 exit. A signal that was not traded keeps a row with
  ``status='skipped'`` and the reason, so a capped or filtered day stays
  measurable. Every row also carries the stock-short counterfactual (one lot of
  the underlying shorted MIS at the signal close) — numbers only, it is never
  an order and never joins a P&L bucket.

P&L convention (#552 rule): ``net_pnl_of_row`` is the ONLY place a trade's net
P&L is derived from its stored fields; ``real_closed_rows`` is the row set every
P&L consumer must read. Quotes (what we SAW) and fills (what was TRANSACTED) are
stored apart so ``fill - quote`` stays measurable — that gap is exactly what the
backtest could not see.
"""

from __future__ import annotations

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
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import scoped_session, sessionmaker
from sqlalchemy.pool import NullPool

from utils.logging import get_logger

logger = get_logger(__name__)

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///db/openalgo.db")

if DATABASE_URL and "sqlite" in DATABASE_URL:
    engine = create_engine(
        DATABASE_URL, poolclass=NullPool, connect_args={"check_same_thread": False}
    )
else:
    engine = create_engine(DATABASE_URL, pool_size=10, max_overflow=20, pool_timeout=10)

db_session = scoped_session(sessionmaker(autocommit=False, autoflush=False, bind=engine))
Base = declarative_base()
Base.query = db_session.query_property()

# ``real``  — money (sandbox book or broker). The only bucket that is summed.
# ``paper`` — the broker REFUSED the entry (placement or post-ACK, #548/#626).
# ``none``  — no order was sent (skipped signal) or it never filled.
REAL_FILL = "real"
PAPER_FILL = "paper"
NONE_FILL = "none"
NON_REAL_FILLS = (PAPER_FILL, NONE_FILL)
TRADE_STATUSES = ("placed", "open", "closed", "rejected", "error", "skipped")


class RedbarTrade(Base):
    """One Red Bar signal: the stock breakdown and (if traded) its ITM put."""

    __tablename__ = "redbar_trades"

    id = Column(Integer, primary_key=True)
    mode = Column(String(10), nullable=False)  # sandbox | live
    trade_date = Column(String(10), nullable=False, index=True)  # YYYY-MM-DD IST
    symbol = Column(String(50), nullable=False)  # the underlying stock
    signal_rank = Column(Integer, nullable=True)  # 1 = earliest signal of the day
    signal_at = Column(DateTime, nullable=True)  # close of the confirming 5m bar, naive UTC
    bar_source = Column(String(16), nullable=True)  # aggregator | history
    # the 09:15-09:20 first candle
    c1_open = Column(Float, nullable=True)
    c1_high = Column(Float, nullable=True)
    c1_low = Column(Float, nullable=True)
    c1_close = Column(Float, nullable=True)
    c1_body_pct = Column(Float, nullable=True)
    pob_level = Column(Float, nullable=True)  # c1_low + pob_frac x range
    # the stock-side trade plan (every exit rule is judged on the STOCK)
    stock_entry = Column(Float, nullable=True)  # the confirming 5m close
    stock_stop = Column(Float, nullable=True)  # first-candle high
    stock_target = Column(Float, nullable=True)  # entry - rr_target x risk
    risk = Column(Float, nullable=True)  # stop - entry
    be_armed = Column(Integer, nullable=False, default=0)  # stop moved to breakeven
    stock_exit = Column(Float, nullable=True)  # stock price the exit rule fired on
    # the option leg
    opt_symbol = Column(String(64), nullable=True)
    strike = Column(Float, nullable=True)
    expiry = Column(String(12), nullable=True)
    expiry_rolled = Column(Integer, nullable=False, default=0)
    lot_size = Column(Integer, nullable=True)
    quantity = Column(Integer, nullable=True)
    entry_quote = Column(Float, nullable=True)  # option LTP at the decision
    entry_bid = Column(Float, nullable=True)
    entry_ask = Column(Float, nullable=True)
    entry_oi_lots = Column(Float, nullable=True)
    entry_volume = Column(Integer, nullable=True)
    entry_order_id = Column(String(64), nullable=True)
    entry_price = Column(Float, nullable=True)  # broker average_price
    entry_qty = Column(Integer, nullable=True)  # broker filled quantity
    entry_at = Column(DateTime, nullable=True)  # naive UTC
    exit_quote = Column(Float, nullable=True)  # option LTP when the exit fired
    exit_order_id = Column(String(64), nullable=True)
    exit_price = Column(Float, nullable=True)  # broker average_price
    exit_at = Column(DateTime, nullable=True)
    exit_reason = Column(String(16), nullable=True)  # sl | be | tgt | time | manual | error
    gross_pnl = Column(Float, nullable=True)
    charges_inr = Column(Float, nullable=True)  # modelled option round trip
    net_pnl = Column(Float, nullable=True)  # derived in ONE place
    # stock-short counterfactual (1 lot of shares, MIS) — numbers only
    shadow_gross = Column(Float, nullable=True)
    shadow_charges = Column(Float, nullable=True)
    status = Column(String(12), nullable=False, default="placed")
    fill = Column(String(8), nullable=False, default=REAL_FILL)
    reason = Column(String(48), nullable=True)  # skip reason when status='skipped'
    error_message = Column(String(255), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class RedbarDay(Base):
    """The 09:20 day verdict + EOD summary for one trade date."""

    __tablename__ = "redbar_days"
    __table_args__ = (UniqueConstraint("trade_date", name="uq_redbar_day"),)

    id = Column(Integer, primary_key=True)
    trade_date = Column(String(10), nullable=False)
    mode = Column(String(10), nullable=True)
    universe = Column(Integer, nullable=True)
    candles = Column(Integer, nullable=True)  # symbols with a first candle
    red_share = Column(Float, nullable=True)
    qualifiers = Column(Integer, nullable=True)  # red with body <= -min_body_pct
    nifty_dist20_pct = Column(Float, nullable=True)
    nifty_ret5_pct = Column(Float, nullable=True)
    oversold = Column(Integer, nullable=True)
    month_net_before = Column(Float, nullable=True)
    tradeable = Column(Integer, nullable=False, default=0)
    skip_reason = Column(String(48), nullable=True)
    config_json = Column(Text, nullable=True)
    summary_json = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class RedbarCurve(Base):
    """A finished day's intra-hold P&L curve (#806). Stored because the broker
    stops serving bars once the contract expires."""

    __tablename__ = "redbar_curves"

    trade_date = Column(String(10), primary_key=True)
    payload_json = Column(Text, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)


class RedbarConfig(Base):
    """Single-row (id=1) UI-editable config. NULL = env seed, then code default."""

    __tablename__ = "redbar_config"

    id = Column(Integer, primary_key=True)
    min_body_pct = Column(Float, nullable=True)
    min_red_share = Column(Float, nullable=True)
    pob_frac = Column(Float, nullable=True)
    rr_target = Column(Float, nullable=True)
    be_at_r = Column(Float, nullable=True)
    max_trades = Column(Integer, nullable=True)
    lots = Column(Integer, nullable=True)
    monthly_stop_inr = Column(Float, nullable=True)
    oversold_pct = Column(Float, nullable=True)
    min_days_to_expiry = Column(Integer, nullable=True)
    itm_steps = Column(Integer, nullable=True)
    min_oi_lots = Column(Integer, nullable=True)
    poll_interval_s = Column(Integer, nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    updated_by = Column(String(64), nullable=True)


CONFIG_FIELDS = (
    "min_body_pct",
    "min_red_share",
    "pob_frac",
    "rr_target",
    "be_at_r",
    "max_trades",
    "lots",
    "monthly_stop_inr",
    "oversold_pct",
    "min_days_to_expiry",
    "itm_steps",
    "min_oi_lots",
    "poll_interval_s",
)


def init_db() -> None:
    """Create the tables if missing (idempotent)."""
    try:
        Base.metadata.create_all(bind=engine)
        logger.info("redbar_* tables ready")
    except Exception as e:
        logger.exception(f"Failed to init redbar tables: {e}")


def _query(fn, label: str, default):
    try:
        return fn()
    except Exception:
        logger.exception("redbar: %s failed", label)
        return default
    finally:
        db_session.remove()


# --------------------------------------------------------------------------- #
# Trades
# --------------------------------------------------------------------------- #
def record_trade(**fields) -> int | None:
    try:
        row = RedbarTrade(**fields)
        db_session.add(row)
        db_session.commit()
        return row.id
    except Exception as e:
        logger.exception(f"Failed to record redbar trade: {e}")
        db_session.rollback()
        return None
    finally:
        db_session.remove()


def update_trade(row_id: int, **fields) -> bool:
    """Update one row. ``gross_pnl``/``net_pnl`` are recomputed from the stored
    prices and charges whenever any of them changes (single derivation point)."""
    try:
        row = db_session.query(RedbarTrade).filter(RedbarTrade.id == row_id).first()
        if row is None:
            return False
        for k, v in fields.items():
            setattr(row, k, v)
        if any(
            k in fields for k in ("entry_price", "exit_price", "charges_inr", "entry_qty", "fill")
        ):
            row.gross_pnl, row.net_pnl = _pnl_from_fields(row)
        db_session.commit()
        return True
    except Exception as e:
        logger.exception(f"Failed to update redbar trade {row_id}: {e}")
        db_session.rollback()
        return False
    finally:
        db_session.remove()


def _pnl_from_fields(row) -> tuple[float | None, float | None]:
    if row.entry_price is None or row.exit_price is None:
        return None, None
    qty = int(row.entry_qty if row.entry_qty is not None else row.quantity or 0)
    gross = (float(row.exit_price) - float(row.entry_price)) * qty
    return round(gross, 2), round(gross - float(row.charges_inr or 0.0), 2)


def net_pnl_of_row(row) -> float | None:
    """The ONE definition of a trade's net P&L. ``None`` for paper, skipped,
    open or unpriced rows — never 0 for "unknown"."""
    if getattr(row, "fill", REAL_FILL) != REAL_FILL or getattr(row, "status", None) != "closed":
        return None
    return _pnl_from_fields(row)[1]


def capital_of_row(row) -> float | None:
    """Premium paid for a filled entry (fill price x filled quantity). ``None``
    for paper, skipped or not-yet-verified rows, where no money was spent."""
    if row.fill != REAL_FILL or row.entry_price is None or not row.entry_qty:
        return None
    return round(float(row.entry_price) * int(row.entry_qty), 2)


def shadow_net_of_row(row) -> float | None:
    """The stock-short counterfactual, net of modelled MIS charges. Numbers only:
    no P&L consumer may add this to ``net_pnl_of_row``."""
    if row.shadow_gross is None:
        return None
    return round(float(row.shadow_gross) - float(row.shadow_charges or 0.0), 2)


def get_trade(row_id: int):
    return _query(
        lambda: db_session.query(RedbarTrade).filter(RedbarTrade.id == row_id).first(),
        "get_trade",
        None,
    )


def trades_for_date(trade_date: str) -> list:
    return _query(
        lambda: db_session.query(RedbarTrade)
        .filter(RedbarTrade.trade_date == trade_date)
        .order_by(RedbarTrade.id)
        .all(),
        "trades_for_date",
        [],
    )


def open_trades(trade_date: str) -> list:
    """REAL rows believed to hold a put today (``placed``/``open``)."""
    return _query(
        lambda: db_session.query(RedbarTrade)
        .filter(
            RedbarTrade.trade_date == trade_date,
            RedbarTrade.status.in_(("placed", "open")),
            RedbarTrade.fill == REAL_FILL,
        )
        .order_by(RedbarTrade.id)
        .all(),
        "open_trades",
        [],
    )


def unclosed_trades() -> list:
    """REAL rows of ANY date still believed to hold a put."""
    return _query(
        lambda: db_session.query(RedbarTrade)
        .filter(RedbarTrade.status.in_(("placed", "open")), RedbarTrade.fill == REAL_FILL)
        .order_by(RedbarTrade.id)
        .all(),
        "unclosed_trades",
        [],
    )


def traded_dates(limit: int = 60) -> list[str]:
    """Dates with a filled REAL trade, newest first."""
    return _query(
        lambda: [
            d
            for (d,) in db_session.query(RedbarTrade.trade_date)
            .filter(
                RedbarTrade.fill == REAL_FILL,
                RedbarTrade.status.in_(("open", "closed")),
                RedbarTrade.entry_price.isnot(None),
            )
            .distinct()
            .order_by(RedbarTrade.trade_date.desc())
            .limit(limit)
        ],
        "traded_dates",
        [],
    )


def recent_trades(limit: int = 50) -> list:
    return _query(
        lambda: db_session.query(RedbarTrade)
        .order_by(RedbarTrade.created_at.desc(), RedbarTrade.id.desc())
        .limit(limit)
        .all(),
        "recent_trades",
        [],
    )


def real_closed_rows(mode: str | None = None, month: str | None = None) -> list:
    """Every closed REAL trade — the only row set a P&L consumer may sum.
    ``month`` (``YYYY-MM``) restricts to trades dated in that month."""

    def _q():
        q = db_session.query(RedbarTrade).filter(
            RedbarTrade.status == "closed",
            RedbarTrade.fill == REAL_FILL,
            RedbarTrade.exit_price.isnot(None),
            RedbarTrade.entry_price.isnot(None),
        )
        if mode:
            q = q.filter(RedbarTrade.mode == mode)
        if month:
            q = q.filter(RedbarTrade.trade_date.like(f"{month}-%"))
        return q.order_by(RedbarTrade.exit_at, RedbarTrade.id).all()

    return _query(_q, "real_closed_rows", [])


def month_real_net(month: str, mode: str | None = None) -> float:
    """Sum of ``net_pnl_of_row`` over the month's closed real trades."""
    total = 0.0
    for r in real_closed_rows(mode=mode, month=month):
        n = net_pnl_of_row(r)
        if n is not None:
            total += n
    return round(total, 2)


_TS_COLS = ("signal_at", "entry_at", "exit_at", "created_at", "updated_at")


def trade_to_dict(r) -> dict:
    out = {c.name: getattr(r, c.name) for c in RedbarTrade.__table__.columns}
    for k in _TS_COLS:
        out[k] = out[k].isoformat() if out[k] else None
    out["be_armed"] = bool(out["be_armed"])
    out["expiry_rolled"] = bool(out["expiry_rolled"])
    out["net_pnl"] = net_pnl_of_row(r)
    out["capital_inr"] = capital_of_row(r)
    out["shadow_net"] = shadow_net_of_row(r)
    qty = r.entry_qty if r.entry_qty is not None else r.quantity
    # a bought put ties up its premium; a refused or skipped one ties up nothing
    out["margin_inr"] = (
        round(r.entry_price * qty, 2) if r.fill == REAL_FILL and r.entry_price and qty else None
    )
    return out


# --------------------------------------------------------------------------- #
# Days
# --------------------------------------------------------------------------- #
def upsert_day(trade_date: str, **fields) -> int | None:
    try:
        row = db_session.query(RedbarDay).filter(RedbarDay.trade_date == trade_date).first()
        if row is None:
            row = RedbarDay(trade_date=trade_date)
            db_session.add(row)
        for k, v in fields.items():
            setattr(row, k, v)
        row.updated_at = datetime.utcnow()
        db_session.commit()
        return row.id
    except Exception as e:
        logger.exception(f"Failed to upsert redbar day {trade_date}: {e}")
        db_session.rollback()
        return None
    finally:
        db_session.remove()


def recent_days(limit: int = 30) -> list:
    return _query(
        lambda: db_session.query(RedbarDay)
        .order_by(RedbarDay.trade_date.desc())
        .limit(limit)
        .all(),
        "recent_days",
        [],
    )


def save_curve(trade_date: str, payload: dict) -> bool:
    import json

    try:
        db_session.merge(RedbarCurve(trade_date=trade_date, payload_json=json.dumps(payload)))
        db_session.commit()
        return True
    except Exception:
        logger.exception("redbar: save_curve failed for %s", trade_date)
        db_session.rollback()
        return False
    finally:
        db_session.remove()


def get_curve(trade_date: str) -> dict | None:
    import json

    def _q():
        row = db_session.get(RedbarCurve, trade_date)
        return json.loads(row.payload_json) if row else None

    return _query(_q, "get_curve", None)


def get_day(trade_date: str):
    return _query(
        lambda: db_session.query(RedbarDay).filter(RedbarDay.trade_date == trade_date).first(),
        "get_day",
        None,
    )


def day_to_dict(d) -> dict:
    import json

    out = {c.name: getattr(d, c.name) for c in RedbarDay.__table__.columns}
    for k in ("created_at", "updated_at"):
        out[k] = out[k].isoformat() if out[k] else None
    for k in ("oversold", "tradeable"):
        out[k] = None if out[k] is None else bool(out[k])
    for k in ("config_json", "summary_json"):
        raw = out.pop(k)
        try:
            out[k.replace("_json", "")] = json.loads(raw) if raw else None
        except (TypeError, ValueError):
            out[k.replace("_json", "")] = None
    return out


# --------------------------------------------------------------------------- #
# Config
# --------------------------------------------------------------------------- #
def get_config() -> dict | None:
    """The UI config row as a dict (None if never saved). NULL fields stay None
    so the service can fall through to the env seed / code default."""
    try:
        row = db_session.query(RedbarConfig).filter(RedbarConfig.id == 1).first()
        if row is None:
            return None
        out = {f: getattr(row, f) for f in CONFIG_FIELDS}
        out["updated_at"] = row.updated_at.isoformat() if row.updated_at else None
        out["updated_by"] = row.updated_by
        return out
    except Exception:
        logger.exception("redbar: get_config failed")
        return None
    finally:
        db_session.remove()


def save_config(values: dict, updated_by: str = "ui") -> dict | None:
    """Upsert the single config row. Only keys in ``CONFIG_FIELDS`` are written;
    a key set to None clears that override. Returns the stored row or None."""
    try:
        row = db_session.query(RedbarConfig).filter(RedbarConfig.id == 1).first()
        if row is None:
            row = RedbarConfig(id=1)
            db_session.add(row)
        for f in CONFIG_FIELDS:
            if f in values:
                setattr(row, f, values[f])
        row.updated_by = updated_by
        row.updated_at = datetime.utcnow()
        db_session.commit()
    except Exception:
        logger.exception("redbar: save_config failed")
        db_session.rollback()
        return None
    finally:
        db_session.remove()
    return get_config()
