"""redbar_put: settle puts a sleeping PC left open, and the intra-hold P&L curve (#806).

**Settling.** On 2026-12-18 the PC was in standby at 15:14, so the flatten and
its retry were both missed and four rows stayed ``open`` for good: rehydrate only
reads today. ``settle_unclosed`` replays the strategy's own stop / breakeven /
target rules over the stock's broker 1m bars, else exits at 15:14, and prices the
put from its own bar. SANDBOX rows only: a live position was closed by the broker
at a price bars cannot tell us, so live rows are only reported.

**Curve.** ``build_curve`` marks each REAL trade at the put's 1m closes against
the fill. The last held point is the journal's own ``gross_pnl``, so the chart
always ends on the number in the trade table. After an early exit the put stays
marked to 15:14 as ``held``: numbers only, never part of any P&L.

Complete days are stored (``redbar_curves``) because Kite drops expired contracts.
Read-only towards the broker: nothing here places an order.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta, timezone

from utils.logging import get_logger

logger = get_logger(__name__)

_IST = timezone(timedelta(hours=5, minutes=30))
EXIT_MIN = 15 * 60 + 14
CURVE_COMPLETE_MIN = 15 * 60 + 45  # Kite's same-day 1m history lags up to ~15 min

Bars = dict[int, dict]


def minute_label(m: int) -> str:
    return f"{m // 60:02d}:{m % 60:02d}"


def _minute(dt_utc_naive: datetime) -> int:
    d = dt_utc_naive + timedelta(hours=5, minutes=30)
    return d.hour * 60 + d.minute


def fetch_bars(symbol: str, trade_date: str, exchange: str) -> Bars:
    """``{start minute since midnight IST: bar}``; empty when unavailable."""
    from services.open15_option_shadow import fetch_1m_bars

    out: Bars = {}
    for b in fetch_1m_bars(symbol, trade_date, exchange=exchange) or []:
        try:
            t = datetime.fromtimestamp(int(b["timestamp"]), _IST)
            out[t.hour * 60 + t.minute] = {k: float(b[k]) for k in ("open", "high", "low", "close")}
        except (KeyError, TypeError, ValueError, OSError):
            continue
    return out


def replay_exit(row, stock: Bars, be_at_r: float) -> tuple[str, int, float] | None:
    """``(reason, minute, stock price)`` the strategy's rules give, or None without bars.

    Starts the minute after entry. Inside one bar the stop is taken before the
    target: the order is unknown, so the worse case is assumed."""
    from services.redbar_put_service import exit_decision

    if EXIT_MIN not in stock:
        return None
    pos = {
        "stock_entry": row.stock_entry,
        "stock_stop": row.stock_stop,
        "stock_target": row.stock_target,
        "risk": row.risk,
        "be_armed": bool(row.be_armed),
    }
    start = _minute(row.entry_at or row.created_at) + 1
    for m in sorted(k for k in stock if start <= k < EXIT_MIN):
        for px in (stock[m]["high"], stock[m]["low"]):
            reason, arm_be = exit_decision(pos, px, be_at_r)
            if reason:
                level = {
                    "sl": row.stock_stop,
                    "be": row.stock_entry,
                    "tgt": row.stock_target,
                }.get(reason, px)
                return reason, m, float(level)
            if arm_be:
                pos["be_armed"] = True
    return "time", EXIT_MIN, stock[EXIT_MIN]["open"]


def settle_unclosed(
    now: datetime,
    be_at_r_for: Callable[[str], float],
    notify: Callable[[str], None],
    bars: Callable[[str, str, str], Bars] | None = None,
) -> list[str]:
    """Close sandbox rows whose session is over. Returns the dates changed.

    A row without usable bars stays open and is retried on the next call."""
    from database import redbar_put_db as db
    from services.redbar_put_service import option_charges, stock_shadow

    fetch = bars or fetch_bars
    today = now.date().isoformat()
    changed: set[str] = set()
    done, live = [], []
    for r in db.unclosed_trades():
        session_over = r.trade_date < today or now.hour * 60 + now.minute >= 15 * 60 + 30
        if not session_over or r.exit_order_id or r.entry_price is None:
            continue  # a pending exit/entry fill belongs to the order-book reconcile
        if r.mode != "sandbox":
            live.append(r.opt_symbol)
            continue
        hit = replay_exit(r, fetch(r.symbol, r.trade_date, "NSE"), be_at_r_for(r.trade_date))
        opt = fetch(r.opt_symbol, r.trade_date, "NFO") if hit else {}
        if not hit or hit[1] not in opt:
            logger.warning("redbar settle: no bars for %s %s", r.trade_date, r.opt_symbol)
            continue
        reason, m, stock_px = hit
        px = opt[m]["open" if reason == "time" else "close"]
        qty = int(r.entry_qty or r.quantity or 0)
        gross, charges = stock_shadow(r.stock_entry, stock_px, qty)
        exit_at = datetime.fromisoformat(r.trade_date) + timedelta(minutes=m - 330)
        if db.update_trade(
            r.id,
            exit_price=px,
            exit_quote=px,
            exit_at=exit_at,
            exit_reason=reason,
            stock_exit=stock_px,
            shadow_gross=gross,
            shadow_charges=charges,
            charges_inr=option_charges(r.entry_price * qty, px * qty),
            status="closed",
            error_message=f"settled from the broker 1m bar at {minute_label(m)} (exit was missed)",
        ):
            changed.add(r.trade_date)
            done.append(f"{r.opt_symbol} {reason} {px}")
    if done:
        notify("⚠️ redbar_put: settled missed sandbox exits from 1m bars: " + "; ".join(done))
    if live:
        notify(
            "🚨 redbar_put: LIVE rows still open after the session, check the broker book: "
            + ", ".join(live)
        )
    return sorted(changed)


def _trade_curve(r, fetch) -> dict:
    qty = int(r.entry_qty or r.quantity or 0)
    entry = _minute(r.entry_at or r.created_at)
    closed = r.status == "closed" and r.exit_at is not None and r.gross_pnl is not None
    end = _minute(r.exit_at) if closed else EXIT_MIN
    opt = fetch(r.opt_symbol, r.trade_date, "NFO")
    # a bar's close is the mark at the START of the next minute
    marks = {m + 1: round((b["close"] - r.entry_price) * qty, 2) for m, b in opt.items()}
    points = [[entry, 0.0]] + [[m, marks[m]] for m in sorted(marks) if entry < m < end]
    held = []
    if closed:
        points.append([max(end, entry + 1), r.gross_pnl])
        if end < EXIT_MIN:
            held = [points[-1]] + [[m, marks[m]] for m in sorted(marks) if end < m <= EXIT_MIN]
    elif marks:
        points += [[m, marks[m]] for m in sorted(marks) if m == EXIT_MIN]
    return {
        "symbol": r.symbol,
        "opt_symbol": r.opt_symbol,
        "quantity": qty,
        "exit_reason": r.exit_reason if closed else None,
        "closed": closed,
        "gross_pnl": r.gross_pnl if closed else None,
        "available": bool(opt),
        "points": points,
        "held": held,
        "held_gross": held[-1][1] if len(held) > 1 else None,
    }


def _portfolio(trades: list[dict]) -> list[list]:
    """Sum of every trade's latest mark; an exited trade keeps its booked P&L."""
    last = dict.fromkeys(range(len(trades)), 0.0)
    by_min: dict[int, dict[int, float]] = {}
    for i, t in enumerate(trades):
        for m, v in t["points"]:
            by_min.setdefault(m, {})[i] = v
    out = []
    for m in sorted(by_min):
        last.update(by_min[m])
        out.append([m, round(sum(last.values()), 2)])
    return out


def build_curve(trade_date: str, now: datetime | None = None, bars=None) -> dict:
    """The day's curve: the stored one, else built from broker 1m bars."""
    from database import redbar_put_db as db

    stored = db.get_curve(trade_date)
    if stored:
        return stored
    now = now or datetime.now(_IST)
    rows = [
        r
        for r in db.trades_for_date(trade_date)
        if r.fill == db.REAL_FILL and r.status in ("open", "closed") and r.entry_price is not None
    ]
    trades = [_trade_curve(r, bars or fetch_bars) for r in rows]
    payload = {
        "date": trade_date,
        "exit_minute": EXIT_MIN,
        "trades": trades,
        "portfolio": _portfolio(trades),
    }
    past = trade_date < now.date().isoformat()
    over = past or now.hour * 60 + now.minute >= CURVE_COMPLETE_MIN
    if over and trades and all(t["closed"] and t["available"] for t in trades):
        db.save_curve(trade_date, payload)
    return payload


__all__ = ["build_curve", "fetch_bars", "replay_exit", "settle_unclosed"]
