"""redbar_put — Red Bar setup 1 on F&O stocks, shorted by buying ITM puts.

Source: Dr. Devendra Pratap Singh's "Advanced Red Bar" setup 1 (Upsurge Club
video). Backtest (backtest/redbar_fno, Dec 2026): on 210 F&O stocks
2024-01 -> 2026-11 the red-day breakdown short (S1a, 2R target) was the only
setup with an edge on the stock; the improved book below was chosen on
2024-25 and checked on 2026 (+Rs4.56L, 8/11 green months, 1 lot per trade,
Black-Scholes-priced puts). A first real-fill check (1-11 Dec 2026, 15 trades,
real Kite 1m option bars) found the simulation optimistic by ~Rs1,200/trade, so
this deployment is a SANDBOX MEASUREMENT: it records the quote at every decision
next to the broker's fill so that gap is measured every day.

Rules (all judged on the STOCK; the put is only the vehicle):

* 09:20:20 ``arm`` — the first 5-minute candle (09:15-09:20) of every F&O stock
  from the in-house scanner's live 5m aggregator (history API fallback for
  missing names). The day trades only if
    - >= ``min_red_share`` of the universe printed a red first candle, and
    - NIFTY is not oversold (previous close <= -``oversold_pct``% vs its
      20-day SMA, or a 5-day return <= -``oversold_pct``%), and
    - the month's REAL net is above -``monthly_stop_inr``.
  A stock QUALIFIES when its first candle is red with body <= -``min_body_pct``%.
* every 5 minutes 09:25:20 -> 14:30:20 ``scan`` — the first closed 5m bar of a
  qualifier that closes below ``c1_low + pob_frac x c1_range`` is the SIGNAL.
  The earliest ``max_trades`` signals of the day are traded (ties: the stronger
  red first candle first); later ones are journalled ``skipped`` with the
  reason. Entry: BUY ``lots`` lots of the ITM put (``itm_steps`` strikes above
  the strike nearest the signal price, nearest expiry >= ``min_days_to_expiry``
  days out — and never inside the broker's physical-delivery block window,
  #669), MIS MARKET.
* ``redbar-put-monitor`` thread (every ``poll_interval_s`` while a put is held)
  — stock stop = first-candle high, target = entry - ``rr_target`` x risk, stop
  moves to the entry price once the stock is ``be_at_r`` x risk in favour.
* 15:14:00 ``flatten`` (+ 15:16 retry) — sell every put still held. The stock
  stops trading at 15:15 (closing auction), so every stock rule ends there.
* 15:35 ``eod_summary`` — fill reconciliation for anything still pending, the
  day row, Telegram.
* monthly stop — once the month's real net reaches -``monthly_stop_inr`` no new
  entries are taken for the rest of the month (exits always run).

Rules carried over from open15/cas_ar, each load-bearing:
* an ACK is not a fill (#626) — every leg is verified through the order book; a
  refused ENTRY is ``fill='paper'`` and never joins P&L; a refused EXIT keeps the
  row open and is retried, never papered.
* only an AFFIRMATIVE zero quantity in the strategy's own position book
  (``mode_key``, #497) stops an exit from being sent; an unreadable book still
  sends (the put is believed held).
* ``net_pnl_of_row`` over ``real_closed_rows`` is the ONE P&L definition (#552).
* the stock-short counterfactual (1 lot of shares, MIS) is journalled on every
  traded row — numbers only, never an order, never in a P&L bucket.

Mode: ``sandbox`` or ``live`` per order via ``resolve_order_mode(STRATEGY_NAME)``
(the /strategies toggle, default-deny sandbox). No env flag, no observe state.

Every external effect is injected with a production default so the decision
logic is unit-testable with no broker, no DB and no clock.
"""

from __future__ import annotations

import json
import os
import threading
import time as _time
from collections.abc import Callable
from datetime import UTC, date, datetime, time, timedelta, timezone
from typing import Any

from utils.logging import get_logger

logger = get_logger(__name__)

_IST = timezone(timedelta(hours=5, minutes=30))
STRATEGY_NAME = "redbar_put"
NOTIFY_EVENT = "redbar_put"
STOCK_EXCHANGE = "NSE"
OPT_EXCHANGE = "NFO"
PRODUCT = "MIS"
MONITOR_THREAD = "redbar-put-monitor"
BOOT_THREAD = "redbar-put-boot"

# Fixed schedule (code constants — the backtest measured exactly these points).
RESET_TIME = time(9, 0)
FIRST_CANDLE = time(9, 15)  # the 09:15-09:20 bar
ARM_TIME = time(9, 20, 20)
SCAN_FIRST = time(9, 25, 0)
ENTRY_CUTOFF = time(14, 30, 0)  # a signal bar must close by 14:30
SCAN_LAST = time(14, 31, 0)
FLATTEN_TIME = time(15, 14, 0)  # stocks stop trading at 15:15 (closing auction)
FLATTEN_RETRY_TIME = time(15, 16, 0)
SUMMARY_TIME = time(15, 35, 0)
BAR_MIN = 5
STALE_SIGNAL_MIN = 10  # a signal bar older than this is journalled, not traded (#624)
FILL_VERIFY_ATTEMPTS = 4
FILL_VERIFY_DELAY_S = 1.5
EXIT_RETRY_GAP_S = 60
HISTORY_FALLBACK_MIN_COVERAGE = 0.5  # aggregator below this -> history API for the gaps

_TERMINAL_UNFILLED = {"rejected", "cancelled", "canceled", "expired"}
_FILLED = {"complete", "completed", "filled", "executed", "traded"}


# --------------------------------------------------------------------------- #
# Tunables (UI row -> REDBAR_* env seed -> code default), clamped
# --------------------------------------------------------------------------- #
DEFAULTS: dict[str, float | int] = {
    "min_body_pct": 0.9,
    "min_red_share": 0.5,
    "pob_frac": 0.44,
    "rr_target": 2.0,
    "be_at_r": 1.0,
    "max_trades": 5,
    "lots": 1,
    "monthly_stop_inr": 50_000.0,
    "oversold_pct": 3.0,
    "min_days_to_expiry": 4,
    "itm_steps": 1,
    "min_oi_lots": 500,
    "poll_interval_s": 5,
}
# field -> (min, max, type). The UI refuses outside these; env seeds are clamped.
BOUNDS: dict[str, tuple[float, float, type]] = {
    "min_body_pct": (0.0, 5.0, float),
    "min_red_share": (0.0, 1.0, float),
    "pob_frac": (0.0, 1.0, float),
    "rr_target": (0.5, 5.0, float),
    "be_at_r": (0.0, 5.0, float),  # 0 = breakeven move off
    "max_trades": (1, 20, int),
    "lots": (1, 10, int),
    "monthly_stop_inr": (0.0, 1_000_000.0, float),  # 0 = monthly stop off
    "oversold_pct": (0.0, 20.0, float),  # 0 = oversold skip off
    "min_days_to_expiry": (0, 20, int),
    "itm_steps": (0, 5, int),  # 0 = ATM
    "min_oi_lots": (0, 5000, int),  # 0 = off; 500 = Zerodha's MIS rule (#595)
    "poll_interval_s": (2, 60, int),
}
ENV_SEEDS = {k: f"REDBAR_{k.upper()}" for k in DEFAULTS}


def _clamp(key: str, v) -> float | int:
    lo, hi, typ = BOUNDS[key]
    return typ(min(max(float(v), lo), hi))


def _env_value(key: str):
    raw = os.getenv(ENV_SEEDS[key])
    if raw is None or str(raw).strip() == "":
        return None
    try:
        return float(raw)
    except (TypeError, ValueError):
        return None


def config_sources(row: dict | None = None) -> dict[str, str]:
    """Where each effective value comes from: ``ui`` | ``env`` | ``default``."""
    row = row or {}
    out = {}
    for k in DEFAULTS:
        if row.get(k) is not None:
            out[k] = "ui"
        elif _env_value(k) is not None:
            out[k] = "env"
        else:
            out[k] = "default"
    return out


def resolve_config(row: dict | None = None) -> dict:
    """Effective config: UI row -> ``REDBAR_*`` env seed -> code default, clamped."""
    row = row or {}
    out = {}
    for k, default in DEFAULTS.items():
        v = row.get(k)
        if v is None:
            v = _env_value(k)
        out[k] = _clamp(k, default if v is None else v)
    return out


def validate_config(body: dict) -> tuple[dict, list[str]]:
    """Validate a POSTed config body -> ``(values_to_store, errors)``. Values
    outside ``BOUNDS`` are REFUSED, never clamped; ``null`` clears an override."""
    values: dict = {}
    errors: list[str] = []
    for key, (lo, hi, typ) in BOUNDS.items():
        if key not in body:
            continue
        v = body[key]
        if v is None or (isinstance(v, str) and v.strip() == ""):
            values[key] = None
            continue
        try:
            f = float(v)
        except (TypeError, ValueError):
            errors.append(f"{key} must be a number")
            continue
        if typ is int and f != int(f):
            errors.append(f"{key} must be a whole number")
            continue
        if not (lo <= f <= hi):
            errors.append(f"{key} must be between {lo:g} and {hi:g}")
            continue
        values[key] = typ(f)
    return values, errors


# --------------------------------------------------------------------------- #
# Pure rules (the backtest's, unchanged)
# --------------------------------------------------------------------------- #
def first_candle(bar: tuple | list | dict | None) -> dict | None:
    """``{open, high, low, close, range, body_pct, red}`` of the 09:15-09:20 bar.
    ``bar`` is ``(ts, o, h, l, c, v)`` or a dict with those keys."""
    if bar is None:
        return None
    try:
        if isinstance(bar, dict):
            o, h, lo, c = (float(bar[k]) for k in ("open", "high", "low", "close"))
        else:
            o, h, lo, c = (float(x) for x in bar[1:5])
    except (TypeError, ValueError, KeyError, IndexError):
        return None
    if o <= 0 or h < lo:
        return None
    return {
        "open": o,
        "high": h,
        "low": lo,
        "close": c,
        "range": h - lo,
        "body_pct": (c / o - 1.0) * 100.0,
        "red": c < o,
    }


def red_share(candles: dict[str, dict]) -> float | None:
    """Share of the universe whose first candle closed red."""
    vals = [bool(c["red"]) for c in candles.values() if c]
    return sum(vals) / len(vals) if vals else None


def qualifies(c1: dict | None, min_body_pct: float) -> bool:
    """A red first candle with body <= -min_body_pct % and a real range."""
    return bool(c1 and c1["red"] and c1["range"] > 0 and c1["body_pct"] <= -float(min_body_pct))


def pob_level(c1: dict, pob_frac: float) -> float:
    """The level a 5m close must break: first-candle low + pob_frac x range."""
    return c1["low"] + float(pob_frac) * c1["range"]


def nifty_regime(closes: list[float], oversold_pct: float) -> dict:
    """NIFTY regime from DAILY closes up to and including the PREVIOUS session
    (``closes[-1]`` = yesterday). Oversold = yesterday's close <= -oversold_pct %
    vs its 20-day SMA, or a 5-day return <= -oversold_pct %. ``oversold_pct`` 0
    turns the rule off. Unknown data -> not oversold (fail open), flagged."""
    out = {"dist20_pct": None, "ret5_pct": None, "oversold": False, "known": False}
    try:
        cl = [float(x) for x in closes if x]
    except (TypeError, ValueError):
        return out
    if len(cl) >= 20:
        sma = sum(cl[-20:]) / 20.0
        out["dist20_pct"] = round((cl[-1] / sma - 1.0) * 100.0, 3)
    if len(cl) >= 6:
        out["ret5_pct"] = round((cl[-1] / cl[-6] - 1.0) * 100.0, 3)
    out["known"] = out["dist20_pct"] is not None or out["ret5_pct"] is not None
    if oversold_pct and oversold_pct > 0:
        lim = -float(oversold_pct)
        out["oversold"] = bool(
            (out["dist20_pct"] is not None and out["dist20_pct"] <= lim)
            or (out["ret5_pct"] is not None and out["ret5_pct"] <= lim)
        )
    return out


def trade_plan(c1: dict, entry: float, rr_target: float) -> dict | None:
    """Stop = first-candle high, target = entry - rr x risk (a SHORT on the stock)."""
    stop = float(c1["high"])
    risk = stop - float(entry)
    if risk <= max(0.05, abs(entry) * 2e-5):
        return None
    return {
        "stock_entry": float(entry),
        "stock_stop": stop,
        "risk": risk,
        "stock_target": float(entry) - float(rr_target) * risk,
    }


def exit_decision(pos: dict, ltp: float | None, be_at_r: float) -> tuple[str | None, bool]:
    """``(reason, be_now_armed)`` for one held put, judged on the stock LTP.

    Stop first (the conservative order the backtest used), then target, then the
    breakeven move. ``reason`` is ``sl`` (stop at the first-candle high), ``be``
    (stop already moved to the entry) or ``tgt``; ``be_now_armed`` is True on the
    poll the stop moves to breakeven (the caller persists it)."""
    if ltp is None or ltp <= 0:
        return None, False
    stop = pos["stock_entry"] if pos.get("be_armed") else pos["stock_stop"]
    if ltp >= stop:
        return ("be" if pos.get("be_armed") else "sl"), False
    if ltp <= pos["stock_target"]:
        return "tgt", False
    if (
        not pos.get("be_armed")
        and be_at_r
        and be_at_r > 0
        and ltp <= pos["stock_entry"] - float(be_at_r) * pos["risk"]
    ):
        return None, True
    return None, False


def pick_itm_put(
    candidates: list[dict],
    spot: float,
    trade_date: str,
    min_days_to_expiry: int,
    itm_steps: int,
) -> dict | None:
    """The put to buy: expiry and ATM strike from open15's ``pick_contract`` (it
    rolls out of the broker's physical-delivery block window, #669) after
    dropping expiries closer than ``min_days_to_expiry`` calendar days (the
    backtest's nearest-expiry->=D+4 rule); then ``itm_steps`` strikes ABOVE the
    ATM (a put is in the money above spot). Falls back to the furthest strike
    available when the chain is shorter than the step."""
    from services.open15_option_shadow import pick_contract

    today = date.fromisoformat(trade_date)
    eligible = []
    for c in candidates:
        try:
            exp = datetime.strptime(str(c["expiry"]).title(), "%d-%b-%y").date()
        except (ValueError, KeyError):
            continue
        if (exp - today).days >= int(min_days_to_expiry):
            eligible.append(c)
    atm = pick_contract(eligible, spot, trade_date)
    if atm is None:
        return None
    same = sorted(
        (c for c in eligible if str(c["expiry"]).title() == str(atm["expiry"]).title()),
        key=lambda c: float(c["strike"]),
    )
    strikes = [float(c["strike"]) for c in same]
    try:
        i = strikes.index(float(atm["strike"]))
    except ValueError:
        return atm
    j = min(i + max(int(itm_steps), 0), len(same) - 1)
    chosen = dict(same[j])
    for k in ("expiry_rolled", "rolled_from"):
        if k in atm:
            chosen[k] = atm[k]
    return chosen


def stock_shadow(entry: float, exit_px: float, shares: int) -> tuple[float, float | None]:
    """Gross + modelled MIS charges of shorting ``shares`` of the stock at the
    signal close and covering at the exit print (numbers only)."""
    gross = round((float(entry) - float(exit_px)) * int(shares), 2)
    try:
        from services.open15_breakout_service import mis_round_trip_charges

        charges = mis_round_trip_charges(float(exit_px) * shares, float(entry) * shares)
    except Exception:
        logger.debug("redbar: MIS charge model unavailable", exc_info=True)
        charges = None
    return gross, charges


def option_charges(buy_value: float, sell_value: float) -> float | None:
    from services.open15_option_shadow import option_round_trip_charges

    return option_round_trip_charges(buy_value, sell_value)


# --------------------------------------------------------------------------- #
# Production seams
# --------------------------------------------------------------------------- #
def _api_key() -> str | None:
    try:
        from database.auth_db import get_first_available_api_key

        return get_first_available_api_key()
    except Exception:
        logger.debug("redbar: api key lookup failed", exc_info=True)
        return None


def production_config_reader() -> dict:
    try:
        from database.redbar_put_db import get_config

        return resolve_config(get_config())
    except Exception:
        logger.exception("redbar: config read failed — env/defaults")
        return resolve_config(None)


def production_universe() -> list[str]:
    """Tradeable F&O STOCKS (the #647 master-contract filter), indices excluded."""
    from services.scanner_presubscribe import resolve_exchange_for_symbol
    from services.scanner_universe import tradeable_universe

    return sorted(
        s for s in tradeable_universe() if resolve_exchange_for_symbol(s) == STOCK_EXCHANGE
    )


def production_bars(symbol: str, d: date) -> list:
    """Today's CLOSED 5m bars ``(ts, o, h, l, c, v)`` (naive IST ts) from the
    in-house scanner aggregator — the same seam intraday_pullback uses."""
    try:
        from services.scanner_service import get_scanner_service

        svc = get_scanner_service()
        if svc is None:
            return []
        return svc.get_today_bars(symbol, d, interval="5m")
    except Exception:
        logger.debug("redbar: aggregator bars failed for %s", symbol, exc_info=True)
        return []


def _ts_ist(ts) -> datetime | None:
    try:
        if isinstance(ts, (int, float)):
            return datetime.fromtimestamp(ts, _IST).replace(tzinfo=None)
        d = datetime.fromisoformat(str(ts))
        return d.astimezone(_IST).replace(tzinfo=None) if d.tzinfo else d
    except Exception:
        return None


def production_history_bars(symbol: str, d: date) -> list:
    """Fallback 5m bars from the broker history API (rate-limited internally)."""
    try:
        from services.history_service import get_history

        ok, payload, _ = get_history(
            symbol=symbol,
            exchange=STOCK_EXCHANGE,
            interval="5m",
            start_date=d.isoformat(),
            end_date=d.isoformat(),
            api_key=_api_key(),
        )
        if not ok:
            return []
        out = []
        for r in (payload or {}).get("data") or []:
            ts = _ts_ist(r.get("timestamp"))
            if ts is None:
                continue
            out.append(
                (
                    ts,
                    float(r["open"]),
                    float(r["high"]),
                    float(r["low"]),
                    float(r["close"]),
                    float(r.get("volume") or 0),
                )
            )
        out.sort(key=lambda b: b[0])
        return out
    except Exception:
        logger.debug("redbar: history bars failed for %s", symbol, exc_info=True)
        return []


def production_nifty_closes(d: date) -> list[float]:
    """NIFTY daily closes for the ~40 sessions BEFORE ``d`` (history API)."""
    try:
        from services.history_service import get_history

        ok, payload, _ = get_history(
            symbol="NIFTY",
            exchange="NSE_INDEX",
            interval="D",
            start_date=(d - timedelta(days=60)).isoformat(),
            end_date=(d - timedelta(days=1)).isoformat(),
            api_key=_api_key(),
        )
        if not ok:
            return []
        rows = []
        for r in (payload or {}).get("data") or []:
            ts = _ts_ist(r.get("timestamp"))
            if ts is None or ts.date() >= d:
                continue
            rows.append((ts, float(r["close"])))
        rows.sort()
        return [c for _, c in rows]
    except Exception:
        logger.exception("redbar: NIFTY daily closes unavailable")
        return []


def production_quote_batch(keys: list[tuple[str, str]]) -> dict[tuple[str, str], dict] | None:
    """``{(symbol, exchange): {ltp, bid, ask, oi, volume}}`` via ONE ``get_multiquotes``."""
    if not keys:
        return {}
    try:
        from services.quotes_service import get_multiquotes

        api_key = _api_key()
        if not api_key:
            logger.warning("redbar: no API key / broker session for quotes")
            return None
        ok, data, _ = get_multiquotes(
            [{"symbol": s, "exchange": e} for s, e in keys], api_key=api_key
        )
        if not ok:
            logger.warning("redbar: batch quote failed: %s", data)
            return None

        def _px(v):
            try:
                f = float(v)
            except (TypeError, ValueError):
                return None
            return f if f > 0 else None

        def _n(v):
            try:
                return int(float(v))
            except (TypeError, ValueError):
                return None

        out: dict[tuple[str, str], dict] = {}
        for r in (data or {}).get("results") or []:
            if not isinstance(r, dict) or r.get("error"):
                continue
            q = r.get("data") or {}
            out[(r.get("symbol"), r.get("exchange"))] = {
                "ltp": _px(q.get("ltp")),
                "bid": _px(q.get("bid")),
                "ask": _px(q.get("ask")),
                "oi": _n(q.get("oi")),
                "volume": _n(q.get("volume")),
            }
        return out
    except Exception:
        logger.exception("redbar: batch quote raised")
        return None


def production_put_candidates(underlying: str) -> list[dict]:
    """Every PE contract of ``underlying`` in the master contract."""
    try:
        from database.symbol import SymToken, db_session

        rows = (
            db_session.query(SymToken)
            .filter(
                SymToken.exchange == OPT_EXCHANGE,
                SymToken.name == underlying,
                SymToken.instrumenttype == "PE",
            )
            .all()
        )
        return [
            {
                "symbol": r.symbol,
                "strike": r.strike,
                "expiry": r.expiry,
                "lotsize": r.lotsize,
                "ticksize": r.tick_size,
            }
            for r in rows
            if r.strike
        ]
    except Exception:
        logger.exception("redbar: master-contract lookup failed for %s", underlying)
        return []
    finally:
        try:
            from database.symbol import db_session

            db_session.remove()
        except Exception:
            pass


def production_order_placer(order: dict) -> dict:
    """Route one MARKET MIS option order through ``place_order`` under the
    strategy's own mode key (sandbox.db unless the /strategies toggle says live)."""
    try:
        from services.place_order_service import place_order

        api_key = _api_key()
        if not api_key:
            return {"status": "error", "message": "no api key available"}
        payload = {
            "apikey": api_key,
            "strategy": STRATEGY_NAME,
            "symbol": order["symbol"],
            "exchange": order.get("exchange", OPT_EXCHANGE),
            "action": order["action"],
            "product": PRODUCT,
            "pricetype": "MARKET",
            "quantity": str(order["quantity"]),
        }
        success, response, _ = place_order(payload, api_key=api_key, mode_key=STRATEGY_NAME)
        response = dict(response or {})
        response.setdefault("status", "success" if success else "error")
        return response
    except Exception as e:
        logger.exception("redbar: order placement raised")
        return {"status": "error", "message": str(e)}


def production_fill_reader(order_id: str) -> dict | None:
    """``{status: filled|rejected|pending, price, qty, message}``. ``average_price``
    is the only "what was transacted" field; ``filled_quantity`` is read by
    presence (#626). ``get_order_status`` answers a sandbox id from sandbox.db."""
    try:
        from services.orderstatus_service import get_order_status

        api_key = _api_key()
        if not api_key:
            return None
        ok, resp, _ = get_order_status(
            {"strategy": STRATEGY_NAME, "orderid": str(order_id)}, api_key=api_key
        )
        if not ok:
            return None
        data = (resp or {}).get("data") or {}
        status = str(data.get("order_status") or data.get("status") or "").lower()
        try:
            avg = float(data["average_price"]) if data.get("average_price") is not None else None
        except (TypeError, ValueError):
            avg = None
        fq = data.get("filled_quantity")
        if fq is None:
            fq = data.get("quantity")
        try:
            fq = int(float(fq)) if fq is not None else None
        except (TypeError, ValueError):
            fq = None
        msg = str(data.get("status_message") or data.get("message") or "").strip() or None
        if status in _TERMINAL_UNFILLED:
            return {"status": "rejected", "price": None, "qty": 0, "message": msg}
        if status in _FILLED and avg and avg > 0:
            return {"status": "filled", "price": avg, "qty": fq, "message": msg}
        return {"status": "pending", "price": None, "qty": None, "message": msg}
    except Exception:
        logger.exception("redbar: order status raised for %s", order_id)
        return None


def production_book_qty(symbol: str, exchange: str) -> int | None:
    """Net quantity in the strategy's OWN book (``mode_key``, #497); None if unreadable."""
    try:
        from services.positionbook_service import get_positionbook

        api_key = _api_key()
        if not api_key:
            return None
        ok, resp, _ = get_positionbook(api_key=api_key, mode_key=STRATEGY_NAME)
        if not ok:
            return None
        for row in (resp or {}).get("data") or []:
            if (
                str(row.get("symbol") or "").upper() == symbol.upper()
                and str(row.get("exchange") or "").upper() == exchange.upper()
            ):
                return int(float(row.get("quantity") or 0))
        return 0
    except Exception:
        logger.exception("redbar: position book read raised for %s", symbol)
        return None


def production_mode_resolver() -> str:
    from services.mode_service import resolve_order_mode

    return resolve_order_mode(STRATEGY_NAME).value


def production_notifier(message: str) -> None:
    try:
        from services.notification_service import get_notification_service

        get_notification_service().notify(NOTIFY_EVENT, message)
    except Exception:
        logger.debug("redbar: notify failed", exc_info=True)


def production_trading_day_checker(d: date) -> bool:
    from services.data_freshness_service import is_trading_day

    return bool(is_trading_day(d, STOCK_EXCHANGE))


def production_month_net(month: str) -> float:
    from database.redbar_put_db import month_real_net

    return month_real_net(month)


def _beat(name: str) -> None:
    try:
        from services.thread_registry import beat

        beat(name)
    except Exception:
        logger.debug("redbar: heartbeat failed", exc_info=True)


def _done(name: str) -> None:
    try:
        from services.thread_registry import done

        done(name)
    except Exception:
        logger.debug("redbar: done mark failed", exc_info=True)


# --------------------------------------------------------------------------- #
# The service
# --------------------------------------------------------------------------- #
class RedbarPutService:
    """Red Bar S1 evaluator + execution + scheduler glue (see module docstring)."""

    def __init__(
        self,
        app=None,
        scheduler=None,
        *,
        universe_provider: Callable[[], list[str]] | None = None,
        bars_provider: Callable[[str, date], list] | None = None,
        history_bars: Callable[[str, date], list] | None = None,
        nifty_closes: Callable[[date], list[float]] | None = None,
        quote_batch: Callable[[list[tuple[str, str]]], dict | None] | None = None,
        put_candidates: Callable[[str], list[dict]] | None = None,
        order_placer: Callable[[dict], dict] | None = None,
        fill_reader: Callable[[str], dict | None] | None = None,
        book_qty: Callable[[str, str], int | None] | None = None,
        mode_resolver: Callable[[], str] | None = None,
        notifier: Callable[[str], None] | None = None,
        trading_day_checker: Callable[[date], bool] | None = None,
        config_reader: Callable[[], dict] | None = None,
        month_net_reader: Callable[[str], float] | None = None,
        now: Callable[[], datetime] | None = None,
        sleep: Callable[[float], None] | None = None,
        start_threads: bool = True,
        journal: bool = True,
    ):
        self.app = app
        self.scheduler = scheduler
        self._universe = universe_provider or production_universe
        self._bars = bars_provider or production_bars
        self._history_bars = history_bars or production_history_bars
        self._nifty_closes = nifty_closes or production_nifty_closes
        self._quote_batch = quote_batch or production_quote_batch
        self._put_candidates = put_candidates or production_put_candidates
        self._order_placer = order_placer or production_order_placer
        self._fill_reader = fill_reader or production_fill_reader
        self._book_qty = book_qty or production_book_qty
        self._mode_resolver = mode_resolver or production_mode_resolver
        self._notify = notifier or production_notifier
        self._trading_day = trading_day_checker or production_trading_day_checker
        self._config_reader = config_reader or production_config_reader
        self._month_net = month_net_reader or production_month_net
        self._now = now or (lambda: datetime.now(_IST))
        self._sleep = sleep or _time.sleep
        self._start_threads = start_threads
        self._journal = journal
        self._lock = threading.RLock()
        self._monitor_thread: threading.Thread | None = None
        self.manual_pause = False
        self.day: dict[str, Any] = self._empty_day()

    # ----- state ---------------------------------------------------------- #
    @staticmethod
    def _empty_day() -> dict:
        return {
            "trade_date": None,
            "armed": False,
            "trading_day": None,
            "config": None,
            "mode": None,
            "universe": 0,
            "candles": {},  # symbol -> first candle dict
            "qualifiers": {},  # symbol -> {c1, level}
            "red_share": None,
            "regime": None,
            "month_net_before": None,
            "tradeable": False,
            "skip_reason": None,
            "signalled": set(),  # symbols whose signal was taken or journalled
            "attempts": 0,  # entries SENT (real + broker-refused) — the max_trades budget
            "month_stopped": False,
            "positions": {},  # row_id -> live position dict
            "skipped": [],
            "last_poll_at": None,
            "n_polls": 0,
            "flattened": False,
            "summary": None,
            "errors": [],
        }

    def trade_date(self) -> str:
        return self._now().date().isoformat()

    def current_mode(self) -> str:
        try:
            return self._mode_resolver()
        except Exception:
            logger.exception("redbar: mode resolve failed — sandbox")
            return "sandbox"

    @staticmethod
    def _utc_naive(dt_ist: datetime) -> datetime:
        if dt_ist.tzinfo is None:
            dt_ist = dt_ist.replace(tzinfo=_IST)
        return dt_ist.astimezone(UTC).replace(tzinfo=None)

    def _ensure_day(self) -> str:
        tds = self.trade_date()
        with self._lock:
            if self.day.get("trade_date") != tds:
                self.day = self._empty_day()
                self.day["trade_date"] = tds
        return tds

    def _db(self):
        from database import redbar_put_db

        return redbar_put_db

    # ----- pause / resume (durable override, the cas_ar pattern) ---------- #
    def _entry_held_by_override(self) -> bool:
        if self.manual_pause:
            return True
        try:
            from database.strategy_runtime_override_db import is_entry_blocked

            blocked, _ov = is_entry_blocked(STRATEGY_NAME)
            return bool(blocked)
        except Exception:
            logger.debug("redbar runtime-override resolve failed; not blocking", exc_info=True)
            return False

    def pause(self) -> dict:
        self.manual_pause = True
        try:
            from database.strategy_runtime_override_db import set_override

            expires = self._now().replace(hour=23, minute=59, second=0, microsecond=0)
            set_override(
                STRATEGY_NAME,
                "pause",
                self._utc_naive(expires),
                reason="operator manual pause",
                set_by=STRATEGY_NAME,
            )
        except Exception:
            logger.exception("redbar: failed to write pause override")
        logger.warning("redbar MANUALLY PAUSED — new entries halted (exits still run)")
        return {"status": "success", "manual_pause": True}

    def resume(self) -> dict:
        self.manual_pause = False
        try:
            from database.strategy_runtime_override_db import clear_override

            clear_override(STRATEGY_NAME)
        except Exception:
            logger.exception("redbar: failed to clear overrides")
        logger.info("redbar RESUMED")
        return {"status": "success", "manual_pause": False}

    # ----- 09:00 reset ---------------------------------------------------- #
    def run_daily_reset(self) -> None:
        with self._lock:
            self.day = self._empty_day()
        logger.info("redbar daily reset")
        self.settle_missed_exits()

    # ----- exits a sleeping PC missed (#806) ------------------------------- #
    def settle_missed_exits(self) -> list[str]:
        """Settle finished sessions' open sandbox rows, refresh those days'
        summaries and store the curves of recent days. Never raises."""
        if not self._journal:
            return []
        try:
            from services import redbar_curve

            db = self._db()
            dates = redbar_curve.settle_unclosed(self._now(), self._be_at_r_for, self._alert)
            today = self.trade_date()
            for d in dates:
                if d != today:  # today's summary is written by run_eod_summary
                    db.upsert_day(d, summary_json=json.dumps(self._summary_for(d, 0)))
            for d in db.traded_dates(limit=5):
                if d < today:
                    redbar_curve.build_curve(d, self._now())
            return dates
        except Exception:
            logger.exception("redbar: settling missed exits raised")
            return []

    def _be_at_r_for(self, trade_date: str) -> float:
        """The breakeven setting that day was armed with."""
        row = self._db().get_day(trade_date)
        try:
            return float(json.loads(row.config_json)["be_at_r"])
        except (AttributeError, KeyError, TypeError, ValueError):
            return float(self._safe_config()["be_at_r"])

    # ----- 09:20:20 arm --------------------------------------------------- #
    def _first_candles(self, universe: list[str], d: date) -> tuple[dict, dict]:
        """First 5m candle per symbol + its source. Aggregator first; when it
        covers less than ``HISTORY_FALLBACK_MIN_COVERAGE`` of the universe (feed
        down / late boot without seeded bars) the gaps come from the history API."""
        candles: dict[str, dict] = {}
        source: dict[str, str] = {}
        for s in universe:
            bars = self._bars(s, d) or []
            bar = next((b for b in bars if _bar_time(b) == FIRST_CANDLE), None)
            c1 = first_candle(bar)
            if c1:
                candles[s], source[s] = c1, "aggregator"
        missing = [s for s in universe if s not in candles]
        if universe and len(candles) / len(universe) < HISTORY_FALLBACK_MIN_COVERAGE and missing:
            logger.warning(
                "redbar: aggregator has a first candle for only %d/%d — history API for %d",
                len(candles),
                len(universe),
                len(missing),
            )
            for s in missing:
                bars = self._history_bars(s, d) or []
                bar = next((b for b in bars if _bar_time(b) == FIRST_CANDLE), None)
                c1 = first_candle(bar)
                if c1:
                    candles[s], source[s] = c1, "history"
        return candles, source

    def arm(self) -> dict:
        tds = self._ensure_day()
        now = self._now()
        today = now.date()
        if self.day.get("armed"):
            return {"status": "already_armed"}
        try:
            trading = bool(self._trading_day(today))
        except Exception:
            logger.exception("redbar: trading-day check raised — assuming trading day")
            trading = True
        with self._lock:
            self.day["trading_day"] = trading
        if not trading:
            logger.info("redbar: %s is not a trading day — idle", tds)
            return {"status": "skipped", "reason": "not_trading_day"}
        cfg = self._safe_config()
        mode = self.current_mode()
        try:
            universe = list(self._universe())
        except Exception:
            logger.exception("redbar: universe build raised")
            universe = []
        candles, sources = self._first_candles(universe, today)
        share = red_share(candles)
        quals = {
            s: {"c1": c, "level": pob_level(c, cfg["pob_frac"]), "source": sources.get(s)}
            for s, c in candles.items()
            if qualifies(c, cfg["min_body_pct"])
        }
        try:
            closes = self._nifty_closes(today) or []
        except Exception:
            logger.exception("redbar: NIFTY closes raised")
            closes = []
        regime = nifty_regime(closes, cfg["oversold_pct"])
        month = today.strftime("%Y-%m")
        try:
            month_net = float(self._month_net(month) or 0.0)
        except Exception:
            logger.exception("redbar: month net read raised — assuming 0")
            month_net = 0.0
        month_stopped = bool(cfg["monthly_stop_inr"] and month_net <= -cfg["monthly_stop_inr"])
        skip = None
        if not candles:
            skip = "no_first_candles"
        elif share is None or share < cfg["min_red_share"]:
            skip = "red_share_below_min"
        elif regime["oversold"]:
            skip = "nifty_oversold"
        elif month_stopped:
            skip = "monthly_stop"
        elif not quals:
            skip = "no_qualifiers"
        with self._lock:
            self.day.update(
                armed=True,
                config=cfg,
                mode=mode,
                universe=len(universe),
                candles=candles,
                qualifiers=quals,
                red_share=share,
                regime=regime,
                month_net_before=month_net,
                month_stopped=month_stopped,
                tradeable=skip is None,
                skip_reason=skip,
            )
        self._rehydrate(tds)
        if self._journal:
            self._db().upsert_day(
                tds,
                mode=mode,
                universe=len(universe),
                candles=len(candles),
                red_share=None if share is None else round(share, 4),
                qualifiers=len(quals),
                nifty_dist20_pct=regime["dist20_pct"],
                nifty_ret5_pct=regime["ret5_pct"],
                oversold=int(bool(regime["oversold"])),
                month_net_before=month_net,
                tradeable=int(skip is None),
                skip_reason=skip,
                config_json=json.dumps(cfg),
            )
        if universe and not candles:
            self._alert(
                f"⚠️ redbar_put: no first candles for {len(universe)} symbols on {tds} "
                "(aggregator AND history empty) — not trading today"
            )
        logger.info(
            "redbar ARMED %s — universe %d, candles %d, red %.0f%%, qualifiers %d, "
            "NIFTY dist20 %s ret5 %s, month net %.0f -> %s",
            tds,
            len(universe),
            len(candles),
            (share or 0) * 100,
            len(quals),
            regime["dist20_pct"],
            regime["ret5_pct"],
            month_net,
            "TRADEABLE" if skip is None else f"skip ({skip})",
        )
        return {
            "status": "armed",
            "tradeable": skip is None,
            "skip_reason": skip,
            "qualifiers": len(quals),
            "red_share": share,
        }

    def _rehydrate(self, tds: str) -> None:
        """A restart must neither lose a held put nor re-decide the day (#624):
        every row already journalled today marks its symbol as signalled and (if
        an order was sent) spends a ``max_trades`` slot; real rows still holding a
        put with no exit sent go back under the monitor."""
        if not self._journal:
            return
        try:
            db = self._db()
            rows = db.trades_for_date(tds)
        except Exception:
            logger.exception("redbar: rehydrate read raised")
            return
        restored = 0
        with self._lock:
            known = {p.get("row_id") for p in self.day["positions"].values()}
            seen_ids = self.day.setdefault("rehydrated_ids", set())
            for r in rows:
                if r.id in seen_ids:
                    continue
                seen_ids.add(r.id)
                self.day["signalled"].add(r.symbol)
                if r.status == "skipped":
                    continue
                self.day["attempts"] += 1
                if (
                    r.fill != db.REAL_FILL
                    or r.status not in ("placed", "open")
                    or r.exit_order_id
                    or r.id in known
                ):
                    continue
                self.day["positions"][r.id] = {
                    "key": r.id,
                    "row_id": r.id,
                    "symbol": r.symbol,
                    "opt_symbol": r.opt_symbol,
                    "lot_size": r.lot_size,
                    "qty": int(r.entry_qty or r.quantity or 0),
                    "status": r.status,
                    "entry_order_id": r.entry_order_id,
                    "entry_price": r.entry_price,
                    "stock_entry": r.stock_entry,
                    "stock_stop": r.stock_stop,
                    "stock_target": r.stock_target,
                    "risk": r.risk,
                    "be_armed": bool(r.be_armed),
                    "last_exit_try": None,
                }
                restored += 1
        if restored:
            logger.warning("redbar: rehydrated %d open position(s) for %s", restored, tds)
            self._ensure_monitor_thread()

    # ----- every 5 minutes: signals --------------------------------------- #
    def scan(self) -> dict:
        now = self._now()
        t = now.time()
        if not (SCAN_FIRST <= t <= SCAN_LAST):
            return {"status": "outside_window"}
        self._ensure_day()
        if not self.day.get("armed"):
            self.arm()
        if not self.day.get("tradeable"):
            return {"status": "not_tradeable", "reason": self.day.get("skip_reason")}
        cfg = self.day["config"]
        today = now.date()
        pending = [s for s in self.day["qualifiers"] if s not in self.day["signalled"]]
        if not pending:
            return {"status": "ok", "signals": 0}
        now_naive = now.replace(tzinfo=None)
        signals = []
        fallback: list[str] = []
        for s in pending:
            q = self.day["qualifiers"][s]
            bars = self._bars(s, today) or []
            hit = None
            seen_post = False
            for b in bars:
                bt = _bar_time(b)
                if bt is None or bt <= FIRST_CANDLE:
                    continue
                end = _bar_end(b)
                if end.time() > ENTRY_CUTOFF or end > now_naive:
                    break  # past the entry cutoff, or a bar that has not closed yet
                seen_post = True
                if float(b[4]) < q["level"]:
                    hit = (end, float(b[4]), "aggregator")
                    break
            if hit:
                signals.append((s, *hit))
            elif not seen_post:
                fallback.append(s)
        if fallback:
            # the aggregator has no post-09:20 bars for these names — read the
            # just-closed bar's close as the quote LTP at the boundary (labelled)
            quotes = self._quote_batch([(s, STOCK_EXCHANGE) for s in fallback]) or {}
            boundary = now.replace(
                minute=(now.minute // BAR_MIN) * BAR_MIN, second=0, microsecond=0
            ).replace(tzinfo=None)
            if boundary.time() <= ENTRY_CUTOFF:
                for s in fallback:
                    ltp = (quotes.get((s, STOCK_EXCHANGE)) or {}).get("ltp")
                    if ltp and ltp < self.day["qualifiers"][s]["level"]:
                        signals.append((s, boundary, float(ltp), "quote"))
        # earliest signal bar first; ties -> the stronger red first candle first
        signals.sort(key=lambda x: (x[1], self.day["qualifiers"][x[0]]["c1"]["body_pct"]))
        taken = 0
        for sym, bar_end, close, src in signals:
            with self._lock:
                self.day["signalled"].add(sym)
            age_min = (now.replace(tzinfo=None) - bar_end).total_seconds() / 60.0
            reason = None
            if age_min > STALE_SIGNAL_MIN:
                reason = "stale_signal"
            elif self._entry_held_by_override():
                reason = "paused"
            elif self.day.get("month_stopped"):
                reason = "monthly_stop"
            elif self.day["attempts"] >= cfg["max_trades"]:
                reason = "max_trades"
            if reason:
                self._journal_skip(sym, bar_end, close, src, reason)
                continue
            if self._enter(sym, bar_end, close, src):
                taken += 1
        return {"status": "ok", "signals": len(signals), "entered": taken}

    def _signal_fields(self, sym: str, bar_end: datetime, close: float, src: str) -> dict:
        q = self.day["qualifiers"][sym]
        c1 = q["c1"]
        return {
            "mode": self.day.get("mode") or self.current_mode(),
            "trade_date": self.day["trade_date"],
            "symbol": sym,
            "signal_at": self._utc_naive(bar_end),
            "bar_source": src,
            "c1_open": c1["open"],
            "c1_high": c1["high"],
            "c1_low": c1["low"],
            "c1_close": c1["close"],
            "c1_body_pct": round(c1["body_pct"], 4),
            "pob_level": round(q["level"], 4),
            "stock_entry": close,
        }

    def _journal_skip(self, sym, bar_end, close, src, reason, **extra) -> int | None:
        fields = self._signal_fields(sym, bar_end, close, src)
        plan = trade_plan(self.day["qualifiers"][sym]["c1"], close, self.day["config"]["rr_target"])
        if plan:
            fields.update(plan)
        fields.update(extra)
        with self._lock:
            self.day["skipped"].append({"symbol": sym, "reason": reason})
        logger.info("redbar signal %s skipped: %s", sym, reason)
        if not self._journal:
            return None
        return self._db().record_trade(status="skipped", fill="none", reason=reason, **fields)

    # ----- entry ---------------------------------------------------------- #
    def _enter(self, sym: str, bar_end: datetime, close: float, src: str) -> bool:
        cfg = self.day["config"]
        c1 = self.day["qualifiers"][sym]["c1"]
        plan = trade_plan(c1, close, cfg["rr_target"])
        if plan is None:
            self._journal_skip(sym, bar_end, close, src, "no_risk")
            return False
        try:
            cands = self._put_candidates(sym) or []
        except Exception:
            logger.exception("redbar: put candidates raised for %s", sym)
            cands = []
        ct = pick_itm_put(
            cands, close, self.day["trade_date"], cfg["min_days_to_expiry"], cfg["itm_steps"]
        )
        if ct is None:
            self._journal_skip(sym, bar_end, close, src, "no_option_contract")
            return False
        lot = int(float(ct.get("lotsize") or 0))
        quotes = self._quote_batch([(ct["symbol"], OPT_EXCHANGE)]) or {}
        oq = quotes.get((ct["symbol"], OPT_EXCHANGE)) or {}
        oi_lots = (oq.get("oi") / lot) if (oq.get("oi") and lot) else None
        opt_fields = {
            "opt_symbol": ct["symbol"],
            "strike": float(ct["strike"]),
            "expiry": str(ct["expiry"]),
            "expiry_rolled": int(bool(ct.get("expiry_rolled"))),
            "lot_size": lot,
            "quantity": lot * int(cfg["lots"]),
            "entry_quote": oq.get("ltp"),
            "entry_bid": oq.get("bid"),
            "entry_ask": oq.get("ask"),
            "entry_oi_lots": None if oi_lots is None else round(oi_lots, 1),
            "entry_volume": oq.get("volume"),
        }
        if lot <= 0:
            self._journal_skip(sym, bar_end, close, src, "no_lot_size", **opt_fields)
            return False
        if not oq.get("ltp"):
            self._journal_skip(sym, bar_end, close, src, "no_option_quote", **opt_fields)
            return False
        # Zerodha refuses MIS on stock options with OI < 500 LOTS (#595). Unknown
        # OI (None / the mapper's 0) fails OPEN — the broker stays the authority.
        if cfg["min_oi_lots"] and oi_lots is not None and oi_lots < cfg["min_oi_lots"]:
            self._journal_skip(sym, bar_end, close, src, "oi_below_broker_min", **opt_fields)
            return False
        fields = {**self._signal_fields(sym, bar_end, close, src), **plan, **opt_fields}
        qty = opt_fields["quantity"]
        res = self._order_placer(
            {"symbol": ct["symbol"], "exchange": OPT_EXCHANGE, "action": "BUY", "quantity": qty}
        )
        with self._lock:
            self.day["attempts"] += 1
        oid = res.get("orderid") if isinstance(res, dict) else None
        if not isinstance(res, dict) or res.get("status") != "success" or not oid:
            msg = (res or {}).get("message") if isinstance(res, dict) else str(res)
            self._journal_entry_row(
                fields, status="rejected", fill="paper", error_message=str(msg)[:250]
            )
            self._alert(f"⚠️ redbar_put: entry {ct['symbol']} refused — {msg}")
            return False
        row_id = self._journal_entry_row(fields, status="placed", entry_order_id=str(oid))
        key = row_id if row_id is not None else f"mem-{oid}"
        pos = {
            "key": key,
            "row_id": row_id,
            "symbol": sym,
            "opt_symbol": ct["symbol"],
            "lot_size": lot,
            "qty": qty,
            "status": "placed",
            "entry_order_id": str(oid),
            "entry_price": None,
            "be_armed": False,
            "last_exit_try": None,
            **plan,
        }
        with self._lock:
            self.day["positions"][key] = pos
        self._verify_entry(pos, attempts=FILL_VERIFY_ATTEMPTS)
        logger.info(
            "redbar ENTRY %s via %s x%d (stock %.2f stop %.2f tgt %.2f) -> %s",
            sym,
            ct["symbol"],
            qty,
            plan["stock_entry"],
            plan["stock_stop"],
            plan["stock_target"],
            pos["status"],
        )
        self._ensure_monitor_thread()
        return True

    def _journal_entry_row(self, fields: dict, **extra) -> int | None:
        if not self._journal:
            return None
        return self._db().record_trade(**fields, **extra)

    def _verify_entry(self, pos: dict, attempts: int = 1) -> str:
        """Ask the order book what really happened to a placed entry (#626)."""
        for i in range(max(1, attempts)):
            res = self._fill_reader(pos["entry_order_id"]) if pos.get("entry_order_id") else None
            st = (res or {}).get("status")
            if st == "filled":
                qty = int(res.get("qty") or pos["qty"])
                with self._lock:
                    pos.update(status="open", entry_price=float(res["price"]), qty=qty)
                if self._journal and pos.get("row_id"):
                    self._db().update_trade(
                        pos["row_id"],
                        status="open",
                        entry_price=float(res["price"]),
                        entry_qty=qty,
                        entry_at=self._utc_naive(self._now()),
                    )
                return "open"
            if st == "rejected":
                with self._lock:
                    pos["status"] = "rejected"
                    self.day["positions"].pop(pos.get("key"), None)
                if self._journal and pos.get("row_id"):
                    self._db().update_trade(
                        pos["row_id"],
                        status="rejected",
                        fill="paper",
                        error_message=(res.get("message") or "rejected after ACK")[:250],
                    )
                self._alert(
                    f"⚠️ redbar_put: {pos['opt_symbol']} entry rejected after ACK — "
                    f"{res.get('message')}"
                )
                return "rejected"
            if i + 1 < attempts:
                self._sleep(FILL_VERIFY_DELAY_S)
        return "placed"

    # ----- risk monitor --------------------------------------------------- #
    def _ensure_monitor_thread(self) -> None:
        if not self._start_threads:
            return
        if self._monitor_thread is not None and self._monitor_thread.is_alive():
            return
        self._monitor_thread = threading.Thread(
            target=self._monitor_loop, name=MONITOR_THREAD, daemon=True
        )
        self._monitor_thread.start()

    def _monitor_loop(self) -> None:
        try:
            while self._now().time() < FLATTEN_TIME:
                _beat(MONITOR_THREAD)
                if not self.day.get("positions"):
                    break
                try:
                    self.poll_once()
                except Exception:
                    logger.exception("redbar: monitor poll raised")
                interval = (self.day.get("config") or resolve_config())["poll_interval_s"]
                self._sleep(interval)
        finally:
            _done(MONITOR_THREAD)

    def poll_once(self) -> dict:
        """One batched quote for every held put + its stock; apply the stock rules."""
        with self._lock:
            positions = list(self.day["positions"].values())
        if not positions:
            return {"status": "flat"}
        for p in positions:
            if p["status"] == "placed":
                self._verify_entry(p)
        held = [p for p in positions if p["status"] == "open"]
        if not held:
            return {"status": "waiting_fill"}
        keys = sorted(
            {(p["symbol"], STOCK_EXCHANGE) for p in held}
            | {(p["opt_symbol"], OPT_EXCHANGE) for p in held}
        )
        quotes = self._quote_batch(keys)
        now = self._now()
        with self._lock:
            self.day["last_poll_at"] = now
            self.day["n_polls"] += 1
        if not quotes:
            return {"status": "no_quotes"}
        be_at_r = self.day["config"]["be_at_r"]
        exits = 0
        for p in held:
            ltp = (quotes.get((p["symbol"], STOCK_EXCHANGE)) or {}).get("ltp")
            opt_ltp = (quotes.get((p["opt_symbol"], OPT_EXCHANGE)) or {}).get("ltp")
            with self._lock:
                p["stock_ltp"], p["opt_ltp"] = ltp, opt_ltp
            reason, arm_be = exit_decision(p, ltp, be_at_r)
            if arm_be:
                with self._lock:
                    p["be_armed"] = True
                if self._journal and p.get("row_id"):
                    self._db().update_trade(p["row_id"], be_armed=1)
                logger.info(
                    "redbar %s: stop moved to breakeven %.2f", p["symbol"], p["stock_entry"]
                )
            if reason:
                if self._exit(p, reason, stock_px=ltp, opt_quote=opt_ltp):
                    exits += 1
        return {"status": "ok", "exits": exits}

    # ----- exit ----------------------------------------------------------- #
    def _exit(self, p: dict, reason: str, stock_px: float | None, opt_quote=None) -> bool:
        now = self._now()
        with self._lock:  # check-and-set: the monitor and the 15:14 flatten never both sell
            last = p.get("last_exit_try")
            if p.get("status") != "open" or (
                last is not None and (now - last).total_seconds() < EXIT_RETRY_GAP_S
            ):
                return False
            p["last_exit_try"] = now
            p["status"] = "exiting"
        book = self._book_qty(p["opt_symbol"], OPT_EXCHANGE)
        if book == 0:
            # an AFFIRMATIVE flat book: sending a SELL would open a naked short
            with self._lock:
                p["status"] = "error"
                self.day["positions"].pop(p.get("key"), None)
            if self._journal and p.get("row_id"):
                self._db().update_trade(
                    p["row_id"],
                    status="error",
                    exit_reason="error",
                    error_message="position book flat at exit — no SELL sent",
                )
            self._alert(
                f"⚠️ redbar_put: {p['opt_symbol']} book is FLAT at exit ({reason}) — nothing sold"
            )
            return False
        res = self._order_placer(
            {
                "symbol": p["opt_symbol"],
                "exchange": OPT_EXCHANGE,
                "action": "SELL",
                "quantity": p["qty"],
            }
        )
        oid = res.get("orderid") if isinstance(res, dict) else None
        if not isinstance(res, dict) or res.get("status") != "success" or not oid:
            msg = (res or {}).get("message") if isinstance(res, dict) else str(res)
            with self._lock:
                p["status"] = "open"
            logger.error("redbar: exit %s refused (%s) — row stays open", p["opt_symbol"], msg)
            self._alert(f"🚨 redbar_put: EXIT {p['opt_symbol']} refused — {msg} (will retry)")
            return False
        fill = None
        for i in range(FILL_VERIFY_ATTEMPTS):
            fill = self._fill_reader(str(oid))
            if (fill or {}).get("status") in ("filled", "rejected"):
                break
            if i + 1 < FILL_VERIFY_ATTEMPTS:
                self._sleep(FILL_VERIFY_DELAY_S)
        st = (fill or {}).get("status")
        if st == "rejected":
            with self._lock:
                p["status"] = "open"
            logger.error("redbar: exit %s rejected after ACK — row stays open", p["opt_symbol"])
            self._alert(
                f"🚨 redbar_put: EXIT {p['opt_symbol']} rejected after ACK — "
                f"{(fill or {}).get('message')} (will retry)"
            )
            return False
        shares = int(p["lot_size"] or 0) * int(self.day["config"]["lots"])
        upd: dict[str, Any] = {
            "exit_order_id": str(oid),
            "exit_reason": reason,
            "exit_quote": opt_quote,
            "exit_at": self._utc_naive(now),
            "stock_exit": stock_px,
        }
        if stock_px and shares:
            g, c = stock_shadow(p["stock_entry"], stock_px, shares)
            upd["shadow_gross"], upd["shadow_charges"] = g, c
        if st == "filled":
            px = float(fill["price"])
            upd["exit_price"] = px
            upd["status"] = "closed"
            if p.get("entry_price"):
                upd["charges_inr"] = option_charges(p["entry_price"] * p["qty"], px * p["qty"])
        else:
            upd["status"] = "open"  # the summary job reconciles the pending exit
        with self._lock:
            p["status"] = "exiting" if st != "filled" else "closed"
            p["exit_order_id"] = str(oid)
            self.day["positions"].pop(p.get("key"), None)
        if self._journal and p.get("row_id"):
            self._db().update_trade(p["row_id"], **upd)
        logger.info(
            "redbar EXIT %s (%s) stock %s -> option %s",
            p["opt_symbol"],
            reason,
            stock_px,
            upd.get("exit_price"),
        )
        if st == "filled":
            self._check_month_stop()
        return True

    def _check_month_stop(self) -> None:
        cfg = self.day.get("config") or {}
        lim = cfg.get("monthly_stop_inr") or 0
        if not lim or self.day.get("month_stopped"):
            return
        try:
            net = float(self._month_net(self._now().strftime("%Y-%m")) or 0.0)
        except Exception:
            logger.exception("redbar: month net read raised")
            return
        if net <= -lim:
            with self._lock:
                self.day["month_stopped"] = True
            self._alert(
                f"🛑 redbar_put: monthly stop hit (month net Rs{net:,.0f} <= -Rs{lim:,.0f}) — "
                "no new entries for the rest of the month"
            )

    # ----- 15:14 flatten -------------------------------------------------- #
    def flatten(self, retry: bool = False) -> dict:
        self._ensure_day()
        if not retry:
            self._rehydrate(self.day["trade_date"])
        with self._lock:
            positions = list(self.day["positions"].values())
        for p in positions:
            if p["status"] == "placed":
                self._verify_entry(p)
        held = [p for p in positions if p["status"] == "open"]
        if not held:
            with self._lock:
                self.day["flattened"] = True
            return {"status": "flat"}
        keys = sorted(
            {(p["symbol"], STOCK_EXCHANGE) for p in held}
            | {(p["opt_symbol"], OPT_EXCHANGE) for p in held}
        )
        quotes = self._quote_batch(keys) or {}
        done = 0
        for p in held:
            if retry:
                p["last_exit_try"] = None
            ltp = (quotes.get((p["symbol"], STOCK_EXCHANGE)) or {}).get("ltp") or p.get("stock_ltp")
            oq = (quotes.get((p["opt_symbol"], OPT_EXCHANGE)) or {}).get("ltp")
            if self._exit(p, "time", stock_px=ltp, opt_quote=oq):
                done += 1
        with self._lock:
            self.day["flattened"] = True
        left = len(held) - done
        if left:
            self._alert(f"🚨 redbar_put: {left} put(s) still held after the 15:14 flatten")
        return {"status": "ok", "exited": done, "left": left}

    def flatten_retry(self) -> dict:
        return self.flatten(retry=True)

    # ----- 15:35 summary -------------------------------------------------- #
    def run_eod_summary(self) -> dict:
        tds = self._ensure_day()
        rec = self._reconcile_pending(tds)
        if not self._journal:
            return {"status": "ok", "reconciled": rec}
        self.settle_missed_exits()
        db = self._db()
        summary = self._summary_for(tds, rec)
        with self._lock:
            self.day["summary"] = summary
        db.upsert_day(tds, summary_json=json.dumps(summary))
        if self.day.get("armed"):
            verdict = (
                "traded"
                if self.day.get("tradeable")
                else f"no trade ({self.day.get('skip_reason')})"
            )
            self._alert(
                f"redbar_put {tds} [{self.day.get('mode')}]: {verdict} — "
                f"{summary['closed']} closed, {summary['wins']} wins, net Rs{summary['net_pnl']:,.0f} "
                f"(stock-short shadow Rs{summary['stock_shadow_net']:,.0f}); "
                f"skipped {summary['skipped']}, paper {summary['paper']}"
                + (f", STILL OPEN {summary['still_open']}" if summary["still_open"] else "")
            )
        return {"status": "ok", **summary}

    def _summary_for(self, tds: str, rec: int) -> dict:
        db = self._db()
        rows = db.trades_for_date(tds)
        real = [r for r in rows if r.fill == db.REAL_FILL and r.status != "skipped"]
        closed = [r for r in real if r.status == "closed"]
        nets = [n for n in (db.net_pnl_of_row(r) for r in closed) if n is not None]
        shadow = [n for n in (db.shadow_net_of_row(r) for r in real) if n is not None]
        slip = []
        for r in real:
            if r.entry_quote and r.entry_price:
                slip.append(r.entry_price - r.entry_quote)
            if r.exit_quote and r.exit_price:
                slip.append(r.exit_quote - r.exit_price)
        return {
            "signals": len(rows),
            "traded": len(real),
            "closed": len(closed),
            "paper": sum(1 for r in rows if r.fill == db.PAPER_FILL),
            "skipped": sum(1 for r in rows if r.status == "skipped"),
            "wins": sum(1 for n in nets if n > 0),
            "net_pnl": round(sum(nets), 2),
            "stock_shadow_net": round(sum(shadow), 2),
            "slippage_per_unit_avg": round(sum(slip) / len(slip), 4) if slip else None,
            "still_open": sum(1 for r in real if r.status in ("placed", "open")),
            "reconciled": rec,
        }

    def _reconcile_pending(self, tds: str) -> int:
        """Price any entry/exit whose fill was still pending (exit_order_id set,
        exit_price missing). Idempotent."""
        if not self._journal:
            return 0
        db = self._db()
        n = 0
        for r in db.trades_for_date(tds):
            if r.fill != db.REAL_FILL or r.status not in ("placed", "open"):
                continue
            upd: dict[str, Any] = {}
            entry_price = r.entry_price
            if entry_price is None and r.entry_order_id:
                f = self._fill_reader(r.entry_order_id)
                if (f or {}).get("status") == "filled":
                    entry_price = float(f["price"])
                    upd.update(entry_price=entry_price, entry_qty=int(f.get("qty") or r.quantity))
                elif (f or {}).get("status") == "rejected":
                    db.update_trade(r.id, status="rejected", fill="paper")
                    n += 1
                    continue
            if r.exit_order_id and r.exit_price is None:
                f = self._fill_reader(r.exit_order_id)
                if (f or {}).get("status") == "rejected":
                    # the SELL never filled: a put may still be held — loud, never papered
                    db.update_trade(
                        r.id,
                        status="error",
                        error_message=f"exit rejected: {(f or {}).get('message')}"[:250],
                    )
                    self._alert(
                        f"🚨 redbar_put: EXIT {r.opt_symbol} was rejected — check the book; "
                        "the broker's MIS square-off is the backstop"
                    )
                    n += 1
                    continue
                if (f or {}).get("status") == "filled":
                    px = float(f["price"])
                    qty = int(upd.get("entry_qty") or r.entry_qty or r.quantity or 0)
                    upd.update(exit_price=px, status="closed")
                    if entry_price:
                        upd["charges_inr"] = option_charges(entry_price * qty, px * qty)
            if upd:
                db.update_trade(r.id, **upd)
                n += 1
        return n

    # ----- misc ----------------------------------------------------------- #
    def _alert(self, message: str) -> None:
        try:
            self._notify(message)
        except Exception:
            logger.debug("redbar: alert failed", exc_info=True)

    def _safe_config(self) -> dict:
        try:
            return self._config_reader()
        except Exception:
            logger.exception("redbar: config read failed")
            return resolve_config(None)

    def get_status(self) -> dict:
        d = self.day
        with self._lock:
            positions = [
                {k: v for k, v in p.items() if k not in ("last_exit_try",)}
                for p in d.get("positions", {}).values()
            ]
            quals = [
                {
                    "symbol": s,
                    "body_pct": round(q["c1"]["body_pct"], 3),
                    "c1_high": q["c1"]["high"],
                    "c1_low": q["c1"]["low"],
                    "level": round(q["level"], 2),
                    "signalled": s in d.get("signalled", set()),
                }
                for s, q in sorted(
                    d.get("qualifiers", {}).items(), key=lambda kv: kv[1]["c1"]["body_pct"]
                )
            ]
        return {
            "strategy": STRATEGY_NAME,
            "trade_date": d.get("trade_date"),
            "mode": d.get("mode") or self.current_mode(),
            "armed": d.get("armed"),
            "manual_pause": self.manual_pause,
            "config": d.get("config") or self._safe_config(),
            "universe": d.get("universe"),
            "candles": len(d.get("candles") or {}),
            "red_share": d.get("red_share"),
            "regime": d.get("regime"),
            "month_net_before": d.get("month_net_before"),
            "month_stopped": d.get("month_stopped"),
            "tradeable": d.get("tradeable"),
            "skip_reason": d.get("skip_reason"),
            "attempts": d.get("attempts"),
            "qualifiers": quals,
            "positions": positions,
            "skipped": list(d.get("skipped") or []),
            "polls": d.get("n_polls"),
            "last_poll_at": d["last_poll_at"].isoformat() if d.get("last_poll_at") else None,
            "summary": d.get("summary"),
            "schedule": {
                "arm": ARM_TIME.isoformat(),
                "scan": f"every {BAR_MIN} min {SCAN_FIRST.isoformat()}-{ENTRY_CUTOFF.isoformat()}",
                "flatten": FLATTEN_TIME.isoformat(),
                "flatten_retry": FLATTEN_RETRY_TIME.isoformat(),
                "summary": SUMMARY_TIME.isoformat(),
            },
        }

    def register_jobs(self, scheduler=None) -> None:
        sched = scheduler or self.scheduler
        if sched is None:
            from services.historify_scheduler_service import get_historify_scheduler

            sched = get_historify_scheduler().scheduler
        self.scheduler = sched
        from apscheduler.triggers.cron import CronTrigger

        global _SINGLETON
        _SINGLETON = self
        if self._journal:
            try:
                from database.redbar_put_db import init_db

                init_db()
            except Exception:
                logger.exception("redbar: journal init failed")

        def _cron(t: time):
            return CronTrigger(
                day_of_week="mon-fri",
                hour=t.hour,
                minute=t.minute,
                second=t.second,
                timezone="Asia/Kolkata",
            )

        jobs = (
            (_daily_reset_job, _cron(RESET_TIME), "redbar_daily_reset", "Red Bar reset (09:00)"),
            (_arm_job, _cron(ARM_TIME), "redbar_arm", "Red Bar arm (09:20:20)"),
            (
                _scan_job,
                CronTrigger(
                    day_of_week="mon-fri",
                    hour="9-14",
                    minute=f"*/{BAR_MIN}",
                    second=20,
                    timezone="Asia/Kolkata",
                ),
                "redbar_scan",
                "Red Bar signal scan (every 5 min 09:25:20-14:30:20)",
            ),
            (_flatten_job, _cron(FLATTEN_TIME), "redbar_flatten", "Red Bar flatten (15:14)"),
            (
                _flatten_retry_job,
                _cron(FLATTEN_RETRY_TIME),
                "redbar_flatten_retry",
                "Red Bar flatten retry (15:16)",
            ),
            (
                _eod_summary_job,
                _cron(SUMMARY_TIME),
                "redbar_eod_summary",
                "Red Bar EOD summary (15:35)",
            ),
        )
        for fn, trig, job_id, name in jobs:
            sched.add_job(fn, trigger=trig, id=job_id, replace_existing=True, name=name)
        logger.info("redbar jobs registered (mode=%s)", self.current_mode())


def _bar_time(bar) -> time | None:
    try:
        ts = bar[0] if not isinstance(bar, dict) else bar["ts"]
        return ts.time().replace(second=0, microsecond=0)
    except Exception:
        return None


def _bar_end(bar) -> datetime:
    ts = bar[0] if not isinstance(bar, dict) else bar["ts"]
    ts = ts.replace(tzinfo=None) if getattr(ts, "tzinfo", None) else ts
    return ts + timedelta(minutes=BAR_MIN)


# --------------------------------------------------------------------------- #
# Module-level scheduler entry points + singleton
# --------------------------------------------------------------------------- #
_SINGLETON: RedbarPutService | None = None


def get_service() -> RedbarPutService | None:
    return _SINGLETON


def _run(method: str) -> None:
    if _SINGLETON is None:
        return
    try:
        getattr(_SINGLETON, method)()
    except Exception:
        logger.exception("redbar %s job raised", method)


def _daily_reset_job() -> None:
    _run("run_daily_reset")


def _arm_job() -> None:
    _run("arm")


def _scan_job() -> None:
    _run("scan")


def _flatten_job() -> None:
    _run("flatten")


def _flatten_retry_job() -> None:
    _run("flatten_retry")


def _eod_summary_job() -> None:
    _run("run_eod_summary")


BOOT_CATCHUP_DELAY_S = 90  # let the broker session / master contract / aggregator settle


def init_redbar_put_service(app=None, scheduler=None) -> RedbarPutService:
    """Build the singleton and register its jobs. Unconditional at boot — trades
    the sandbox book by default; the /strategies toggle is the only way live."""
    svc = RedbarPutService(app=app, scheduler=scheduler)
    svc.register_jobs(scheduler)
    _start_boot_catchup(svc)
    return svc


def _start_boot_catchup(svc: RedbarPutService) -> None:
    """A restart inside the session must neither lose the day nor strand a put:
    booted after 09:20:20 and before 15:14 -> arm (which also rehydrates today's
    open rows and restarts the monitor); booted between 15:14 and 15:25 -> run
    the flatten for anything still held (MIS F&O auto square-off is ~15:26)."""

    def _catchup():
        try:
            svc._sleep(BOOT_CATCHUP_DELAY_S)
            t = svc._now().time()
            if ARM_TIME <= t < FLATTEN_TIME:
                logger.info("redbar boot catch-up: arming / rehydrating")
                svc.arm()
            elif FLATTEN_TIME <= t < time(15, 25):
                logger.info("redbar boot catch-up: flattening")
                svc.flatten()
            svc.settle_missed_exits()
        except Exception:
            logger.exception("redbar boot catch-up raised")
        finally:
            _done(BOOT_THREAD)

    threading.Thread(target=_catchup, name=BOOT_THREAD, daemon=True).start()


__all__ = [
    "BOUNDS",
    "DEFAULTS",
    "RedbarPutService",
    "STRATEGY_NAME",
    "config_sources",
    "exit_decision",
    "first_candle",
    "get_service",
    "init_redbar_put_service",
    "nifty_regime",
    "pick_itm_put",
    "pob_level",
    "qualifies",
    "red_share",
    "resolve_config",
    "stock_shadow",
    "trade_plan",
    "validate_config",
]
