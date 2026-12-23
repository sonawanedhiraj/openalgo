"""results_gap — trade F&O stocks that gap after quarterly results (issue #841).

Research: R116 to R118 (docs/research/strategy/news_event_study/
2026-12-22_r118_results_gap_search.md). Only filings made outside market hours
count, and only the first filing for a quarter. The gap is the 09:30 price
against the last price before the filing.

* Rule A, 09:30: the stock is down ``rule_a_gap_pct`` or more -> SHORT.
* Rule B, 10:30: the gap is ``rule_b_gap_pct`` or more either way, NIFTY rose
  over the previous 20 sessions, and the stock moved further in the gap's
  direction since 09:30 -> trade WITH the gap. A rule A filing is not reused.
* At most ``max_open`` trades at once, biggest gap first.
* Exits, all judged on the STOCK: ``stop_pct`` against the trade at any time,
  ``day1_cut_pct`` against it at 15:10 on the entry day, else 15:14 on day 3.

``vehicle`` decides what is bought or sold:

* ``cash``    — delivery shares (CNC) for ``cash_per_trade_inr``. LONG only:
  delivery shares cannot be shorted, so a short is recorded as skipped.
* ``futures`` — ``lots`` of the stock future (NRML), long or short.
* ``options`` — BUY ``lots`` of a call (long) or put (short), ``itm_steps``
  strikes in the money (NRML), if its open interest is ``min_oi_lots`` or more.

All state is in the database and one job, ``tick``, does everything once a
minute, so a restart neither loses nor repeats a trade.

Rules shared with the other strategies: an accepted order is not a fill (#626);
positions are read back from the book the order went to (``mode_key``, #497);
a futures or options exit is never sent when that book is known to be flat,
because it would open a new position. Orders go to the sandbox unless the
/strategies toggle says live.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta, timezone
from time import sleep

from utils.logging import get_logger

logger = get_logger(__name__)

_IST = timezone(timedelta(hours=5, minutes=30))
STRATEGY_NAME = "results_gap"
VEHICLES = ("cash", "futures", "options")

ARM_TIME = time(9, 20)
RULE_A_TIME = time(9, 30)
RULE_B_TIME = time(10, 30)
RULE_WINDOW = timedelta(minutes=5)  # later than this the entry price is a different trade
DAY1_CUT_TIME = time(15, 11)  # the 15:10 one-minute bar has closed
EXIT_TIME = time(15, 14)
CASH_END = time(15, 15)  # NSE's closing auction takes no market orders (#512)
TICK_START, TICK_END = time(9, 16), time(15, 29)
SUMMARY_TIME = time(15, 45)

MARKET_OPEN, LAST_INTRADAY = time(9, 15), time(15, 0)
HOLD_DAYS = 3
TREND_SESSIONS = 20
EXPIRY_BUFFER_DAYS = 2  # days a contract must still have after the planned exit
CORPORATE_ACTION_PCT = 20.0  # a bigger gap is a split or demerger, not a reaction
MAX_REF_AGE = timedelta(days=6)
FEED_LOOKBACK_DAYS = 7
EXIT_RETRY = timedelta(minutes=5)  # between attempts at a refused exit


# --------------------------------------------------------------------------- #
# Settings (saved value, else default)
# --------------------------------------------------------------------------- #
DEFAULTS: dict = {
    "vehicle": "futures",
    "max_open": 4,
    "lots": 1,
    "cash_per_trade_inr": 100_000.0,
    "itm_steps": 3,
    "min_oi_lots": 500,
    "rule_a_gap_pct": 5.0,
    "rule_b_gap_pct": 3.0,
    "day1_cut_pct": 2.0,
    "stop_pct": 7.0,
}
BOUNDS: dict[str, tuple[float, float, type]] = {
    "max_open": (1, 20, int),
    "lots": (1, 10, int),
    "cash_per_trade_inr": (5_000.0, 2_500_000.0, float),
    "itm_steps": (0, 5, int),
    "min_oi_lots": (0, 5000, int),  # 0 = off
    "rule_a_gap_pct": (1.0, 20.0, float),
    "rule_b_gap_pct": (1.0, 20.0, float),
    "day1_cut_pct": (0.0, 10.0, float),  # 0 = off
    "stop_pct": (0.0, 20.0, float),  # 0 = off
}


def resolve_config(row: dict | None = None) -> dict:
    row = row or {}
    return {k: d if row.get(k) is None else row[k] for k, d in DEFAULTS.items()}


def validate_config(body: dict) -> tuple[dict, list[str]]:
    """``(values, errors)``. A bad value is refused, never adjusted; null clears it."""
    values: dict = {}
    errors: list[str] = []
    for key in DEFAULTS:
        if key not in body:
            continue
        v = body[key]
        if v is None:
            values[key] = None
        elif key == "vehicle":
            if v in VEHICLES:
                values[key] = v
            else:
                errors.append(f"vehicle must be one of {', '.join(VEHICLES)}")
        else:
            lo, hi, typ = BOUNDS[key]
            try:
                f = float(v)
            except (TypeError, ValueError):
                errors.append(f"{key} must be a number")
                continue
            if not lo <= f <= hi:
                errors.append(f"{key} must be between {lo:g} and {hi:g}")
            elif typ is int and f != int(f):
                errors.append(f"{key} must be a whole number")
            else:
                values[key] = typ(f)
    return values, errors


# --------------------------------------------------------------------------- #
# Pure rules
# --------------------------------------------------------------------------- #
def entry_session(
    announced_at: datetime, is_trading: Callable[[date], bool], next_day: Callable[[date], date]
) -> date | None:
    """The session that first trades on the filing, or None for a filing made
    while the market was open (the research did not trade those)."""
    d, t = announced_at.date(), announced_at.time()
    if not is_trading(d):
        return next_day(d)
    if t < MARKET_OPEN:
        return d
    return None if t < LAST_INTRADAY else next_day(d)


def nifty_trend_pct(closes: list[float], price: float, announced_at: datetime) -> float | None:
    """NIFTY's change over 20 sessions up to the filing. ``closes`` holds the
    completed sessions before the filing, oldest first."""
    # After the close the latest completed close IS ``price``, so go one further back.
    back = TREND_SESSIONS + (1 if announced_at.time() >= time(15, 30) else 0)
    if len(closes) < back or not closes[-back]:
        return None
    return (price / closes[-back] - 1) * 100


def rule_a(move_pct: float, gap_pct: float) -> str | None:
    return "SHORT" if move_pct <= -gap_pct else None


def rule_b(
    move_pct: float, trend_pct: float | None, p0930: float, p1030: float, gap_pct: float
) -> str | None:
    if abs(move_pct) < gap_pct or trend_pct is None or trend_pct <= 0:
        return None
    if move_pct > 0 and p1030 > p0930:
        return "LONG"
    if move_pct < 0 and p1030 < p0930:
        return "SHORT"
    return None


def stock_move_pct(side: str, entry: float, price: float) -> float:
    """The stock's move in the trade's favour, in percent."""
    return (price / entry - 1) * 100 * (1 if side == "LONG" else -1)


def _expiry(raw: str) -> date | None:
    try:
        return datetime.strptime(str(raw).title(), "%d-%b-%y").date()
    except ValueError:
        return None


def pick_contract(
    candidates: list[dict], exit_day: date, price: float, side: str, itm_steps: int | None
) -> dict | None:
    """Nearest expiry that outlives the planned exit by two days. For options
    (``itm_steps`` set) also the strike that many steps in the money: below the
    price for a call, above it for a put."""
    last_ok = exit_day + timedelta(days=EXPIRY_BUFFER_DAYS)
    dated = [(e, c) for c in candidates if (e := _expiry(c["expiry"])) and e >= last_ok]
    if not dated:
        return None
    first = min(e for e, _ in dated)
    chain = sorted((c for e, c in dated if e == first), key=lambda c: float(c["strike"] or 0))
    if itm_steps is None:
        return chain[0]
    at = min(range(len(chain)), key=lambda i: abs(float(chain[i]["strike"]) - price))
    i = at + itm_steps * (-1 if side == "LONG" else 1)
    return chain[i] if 0 <= i < len(chain) else None


def futures_charges(buy_value: float, sell_value: float) -> float:
    """Zerodha round trip on stock futures: STT 0.05% on the sale (from April
    2026), NSE 0.00183%, SEBI Rs10/crore, stamp 0.002% on the purchase, Rs20 an
    order, 18% GST. The same rates the backtest used."""
    turnover = buy_value + sell_value
    exch, sebi, broker = 0.0000183 * turnover, 0.000001 * turnover, 40.0
    return round(
        0.0005 * sell_value
        + exch
        + sebi
        + 0.00002 * buy_value
        + broker
        + 0.18 * (exch + sebi + broker),
        2,
    )


def round_trip_charges(
    vehicle: str, action: str, entry: float, exit_px: float, qty: int
) -> float | None:
    buy, sell = (entry, exit_px) if action == "BUY" else (exit_px, entry)
    buy, sell = buy * qty, sell * qty
    if vehicle == "futures":
        return futures_charges(buy, sell)
    if vehicle == "options":
        from services.open15_option_shadow import option_round_trip_charges

        return option_round_trip_charges(buy, sell)
    from services.cas_auction_reversal_service import cnc_round_trip_charges

    return cnc_round_trip_charges(buy, sell)


# --------------------------------------------------------------------------- #
# Outside world. Shared readers come from the strategies that already have them.
# --------------------------------------------------------------------------- #
def _feed(start: date, end: date) -> list[dict]:
    from services.nse_results_feed import fetch_announcements, parse_results

    return parse_results(fetch_announcements(start, end))


def _fno_stocks() -> set[str]:
    from services.option_liquidity_service import option_underlyings

    return option_underlyings()


def _bars_1m(symbol: str, exchange: str, start: date, end: date) -> list[tuple]:
    """``(minute start, open, close)`` in IST, oldest first."""
    from services.history_service import get_history
    from services.redbar_put_service import _api_key, _ts_ist

    ok, payload, _ = get_history(
        symbol=symbol,
        exchange=exchange,
        interval="1m",
        start_date=start.isoformat(),
        end_date=end.isoformat(),
        api_key=_api_key(),
    )
    if not ok:
        logger.warning("results_gap: no 1m bars for %s: %s", symbol, payload)
        return []
    rows = ((payload or {}).get("data")) or []
    out = [(_ts_ist(r.get("timestamp")), float(r["open"]), float(r["close"])) for r in rows]
    return sorted(b for b in out if b[0] is not None)


def _nifty_closes(d: date) -> list[float]:
    from services.redbar_put_service import production_nifty_closes

    return production_nifty_closes(d)


def _quotes(keys: list[tuple[str, str]]) -> dict:
    from services.redbar_put_service import production_quote_batch

    return production_quote_batch(keys) or {}


def _contracts(underlying: str, kind: str) -> list[dict]:
    """Every ``FUT`` / ``CE`` / ``PE`` contract of a stock in the master contract."""
    from database.symbol import SymToken, db_session

    try:
        rows = db_session.query(SymToken).filter(
            SymToken.exchange == "NFO",
            SymToken.name == underlying,
            SymToken.instrumenttype == kind,
        )
        return [
            {"symbol": r.symbol, "strike": r.strike, "expiry": r.expiry, "lotsize": r.lotsize}
            for r in rows
        ]
    finally:
        db_session.remove()


def _place(order: dict) -> dict:
    """One MARKET order under the strategy's own key: sandbox unless toggled live."""
    from services.place_order_service import place_order
    from services.redbar_put_service import _api_key

    api_key = _api_key()
    if not api_key:
        return {"status": "error", "message": "no api key available"}
    payload = {
        "apikey": api_key,
        "strategy": STRATEGY_NAME,
        "pricetype": "MARKET",
        **order,
        "quantity": str(order["quantity"]),
    }
    ok, resp, _ = place_order(payload, api_key=api_key, mode_key=STRATEGY_NAME)
    return {"status": "success" if ok else "error", **(resp or {})}


def _fill(order_id: str) -> dict | None:
    from services.redbar_put_service import production_fill_reader

    return production_fill_reader(order_id)


def _book_qty(symbol: str, exchange: str, product: str) -> int | None:
    """Signed quantity in the strategy's own book; None when it cannot be read."""
    from services.positionbook_service import get_positionbook
    from services.redbar_put_service import _api_key

    ok, resp, _ = get_positionbook(api_key=_api_key(), mode_key=STRATEGY_NAME)
    if not ok:
        return None
    want = (symbol, exchange, product)
    return sum(
        int(float(p.get("quantity") or 0))
        for p in (resp or {}).get("data") or []
        if (p.get("symbol"), p.get("exchange"), p.get("product")) == want
    )


def _mode() -> str:
    from services.mode_service import resolve_order_mode

    return resolve_order_mode(STRATEGY_NAME).value


def _notify(message: str) -> None:
    from services.notification_service import get_notification_service

    get_notification_service().notify(STRATEGY_NAME, message)


def _is_trading_day(d: date) -> bool:
    from services.cas_auction_reversal_service import production_trading_day_checker

    return production_trading_day_checker(d)


def _next_trading_day(d: date) -> date:
    from services.cas_auction_reversal_service import production_next_trading_day

    return production_next_trading_day(d)


def _config() -> dict:
    from database.results_gap_db import get_config

    return resolve_config(get_config())


@dataclass
class Seams:
    """Everything outside this module, replaceable in tests and replays."""

    feed: Callable = _feed
    fno_stocks: Callable = _fno_stocks
    bars_1m: Callable = _bars_1m
    nifty_closes: Callable = _nifty_closes
    quotes: Callable = _quotes
    contracts: Callable = _contracts
    place: Callable = _place
    fill: Callable = _fill
    book_qty: Callable = _book_qty
    mode: Callable = _mode
    notify: Callable = _notify
    is_trading_day: Callable = _is_trading_day
    next_trading_day: Callable = _next_trading_day
    config: Callable = _config
    now: Callable = lambda: datetime.now(_IST)
    sleep: Callable = sleep


# --------------------------------------------------------------------------- #
# The service
# --------------------------------------------------------------------------- #
class ResultsGapService:
    def __init__(self, seams: Seams | None = None):
        self.x = seams or Seams()
        self._lock = threading.RLock()
        self._arm_lock = threading.Lock()
        self._exit_tried: dict[int, datetime] = {}
        self._alerted: set[str] = set()
        self.last_tick_at: datetime | None = None
        self.prices: dict[str, float] = {}

    # ----- small helpers -------------------------------------------------- #
    @staticmethod
    def _db():
        from database import results_gap_db

        return results_gap_db

    def _now(self) -> datetime:
        return self.x.now()

    def _today(self) -> str:
        return self._now().date().isoformat()

    def _utc(self) -> datetime:
        return self._now().astimezone(UTC).replace(tzinfo=None)

    def _alert(self, message: str, once: str | None = None) -> None:
        """Telegram. ``once`` sends a message with that key a single time a day."""
        if once:
            key = f"{self._today()}:{once}"
            if key in self._alerted:
                return
            self._alerted.add(key)
        logger.warning("results_gap: %s", message)
        try:
            self.x.notify(f"results_gap: {message}")
        except Exception:
            logger.exception("results_gap: notify failed")

    def paused(self) -> bool:
        from database.strategy_runtime_override_db import is_entry_blocked

        return bool(is_entry_blocked(STRATEGY_NAME)[0])

    def pause(self) -> dict:
        """Hold new entries for the rest of today. Exits still run."""
        from database.strategy_runtime_override_db import set_override

        end = self._now().replace(hour=23, minute=59, second=0, microsecond=0)
        set_override(
            STRATEGY_NAME,
            "pause",
            end.astimezone(UTC).replace(tzinfo=None),
            reason="operator manual pause",
            set_by=STRATEGY_NAME,
        )
        return {"status": "success", "paused": True}

    def resume(self) -> dict:
        from database.strategy_runtime_override_db import clear_override

        clear_override(STRATEGY_NAME)
        return {"status": "success", "paused": False}

    # ----- 09:20: which stocks reported ----------------------------------- #
    def arm(self) -> dict:
        """Store new results filings and, for today's, the prices before them."""
        today = self._now().date()
        if not self.x.is_trading_day(today):
            return {"status": "not_trading_day"}
        with self._arm_lock:
            db, tds = self._db(), today.isoformat()
            day = db.get_day(tds)
            if day is not None and day.armed_at is not None:
                return {"status": "already_armed"}
            stocks = self.x.fno_stocks()
            if not stocks:
                raise RuntimeError("master contract has no F&O stocks yet")
            found = self.x.feed(today - timedelta(days=FEED_LOOKBACK_DAYS), today)
            rows = []
            for f in found:
                if f["symbol"] not in stocks:
                    continue
                s = entry_session(f["announced_at"], self.x.is_trading_day, self.x.next_trading_day)
                note = None if s else "filed_in_market_hours"
                rows.append({**f, "session_date": s.isoformat() if s else None, "note": note})
            db.add_filings(rows)
            first = db.first_filing_ids()
            todays = db.filings(tds, limit=500)
            closes = self.x.nifty_closes(today) if todays else []
            nifty = self._bars_before("NIFTY", "NSE_INDEX", today) if todays else []
            if todays and not (closes and nifty):
                raise RuntimeError("no NIFTY history yet, is the broker connected?")
            for f in todays:
                if first.get((f.symbol, f.period_end)) != f.seq_id:
                    db.update_filing(f.id, note="refiled")
                    continue
                db.update_filing(f.id, **self._before_filing(f, today, closes, nifty))
            db.update_day(tds, armed_at=self._utc())
        logger.info("results_gap armed %s: %d results filings to watch", tds, len(todays))
        return {"status": "armed", "filings": len(todays)}

    def _bars_before(self, symbol: str, exchange: str, today: date) -> list[tuple]:
        # Today's bars are never needed: every filing used here came before 09:15.
        start = today - timedelta(days=MAX_REF_AGE.days + FEED_LOOKBACK_DAYS)
        midnight = datetime.combine(today, time(0))
        return [b for b in self.x.bars_1m(symbol, exchange, start, today) if b[0] < midnight]

    def _before_filing(self, f, today: date, closes: list[float], nifty: list[tuple]) -> dict:
        def last_close(bars):
            done = [b for b in bars if b[0] + timedelta(minutes=1) <= f.announced_at]
            return done[-1] if done else None

        ref = last_close(self._bars_before(f.symbol, "NSE", today))
        nref = last_close(nifty)
        if ref is None or f.announced_at - ref[0] > MAX_REF_AGE:
            return {"note": "no_price_before_filing"}
        # A filing made 15:00-15:30 came before that day's close was known.
        on_last_session = nifty[-1][0].date() == f.announced_at.date()
        before_close = on_last_session and f.announced_at.time() < time(15, 30)
        known = closes[:-1] if before_close else closes
        trend = nifty_trend_pct(known, nref[2], f.announced_at) if nref else None
        return {
            "ref_price": ref[2],
            "nifty_trend_pct": None if trend is None else round(trend, 4),
            "note": None if trend is not None else "no_nifty_trend",
        }

    # ----- every minute -------------------------------------------------- #
    def tick(self) -> None:
        now = self._now()
        if not TICK_START <= now.time() <= TICK_END or not self.x.is_trading_day(now.date()):
            return
        with self._lock:
            self.last_tick_at = now
            self._manage_open()
        # Outside the lock and after the exits: this can take a minute.
        if now.time() >= time(9, 24):
            self._late_arm()
        with self._lock:
            self._run_rule("A", RULE_A_TIME, self._rule_a_signals)
            self._run_rule("B", RULE_B_TIME, self._rule_b_signals)

    def _late_arm(self) -> None:
        now = self._now()
        if now.time() > (datetime.combine(now.date(), RULE_B_TIME) + RULE_WINDOW).time():
            return
        try:
            self.arm()
        except Exception as e:
            logger.exception("results_gap: arm failed")
            self._alert(f"could not read today's results filings yet ({e}). Retrying.", "arm")

    # ----- entries -------------------------------------------------------- #
    def _run_rule(self, rule: str, at: time, signals: Callable) -> None:
        now = self._now()
        start = datetime.combine(now.date(), at, tzinfo=now.tzinfo)
        if now < start:
            return
        db, tds = self._db(), self._today()
        day = db.get_day(tds)
        done = f"rule_{rule.lower()}_at"
        if day is not None and getattr(day, done) is not None:
            return
        if now > start + RULE_WINDOW:
            self._alert(
                f"rule {rule} was missed today: OpenAlgo was not ready at {at:%H:%M}.", rule
            )
            db.update_day(tds, **{done: self._utc(), "note": f"rule {rule} missed"})
            return
        if day is None or day.armed_at is None:
            return  # the next tick tries again
        rows = [f for f in db.filings(tds, limit=500) if f.ref_price and f.note != "refiled"]
        if rows:
            quotes = self.x.quotes([(f.symbol, "NSE") for f in rows])
            prices = {f.id: (quotes.get((f.symbol, "NSE")) or {}).get("ltp") for f in rows}
            if not any(prices.values()):
                self._alert(f"no stock prices for rule {rule}. Retrying.", f"prices{rule}")
                return
            cfg = self.x.config()
            found = signals(rows, prices, cfg)
            for f, side, price, move in sorted(found, key=lambda s: -abs(s[3])):
                self._enter(f, rule, side, price, move, cfg)
        db.update_day(tds, **{done: self._utc()})

    def _rule_a_signals(self, rows: list, prices: dict, cfg: dict) -> list[tuple]:
        out = []
        for f in rows:
            price = prices[f.id]
            if not price:
                continue
            move = (price / f.ref_price - 1) * 100
            upd = {"price_0930": price, "move_pct": round(move, 4)}
            side = rule_a(move, cfg["rule_a_gap_pct"])
            if abs(move) > CORPORATE_ACTION_PCT:
                upd["note"] = "gap_over_20pct"
            elif side:
                upd["signal"] = "A"
                out.append((f, side, price, move))
            self._db().update_filing(f.id, **upd)
        return out

    def _rule_b_signals(self, rows: list, prices: dict, cfg: dict) -> list[tuple]:
        out = []
        for f in rows:
            price, p0930 = prices[f.id], f.price_0930
            if not price or f.signal == "A":
                continue
            if p0930 is None:  # OpenAlgo was not running at 09:30
                p0930 = self._price_at_0930(f.symbol)
                if p0930 is None:
                    continue
            move = (p0930 / f.ref_price - 1) * 100
            upd = {"price_0930": p0930, "move_pct": round(move, 4), "price_1030": price}
            side = rule_b(move, f.nifty_trend_pct, p0930, price, cfg["rule_b_gap_pct"])
            if abs(move) > CORPORATE_ACTION_PCT:
                upd["note"] = "gap_over_20pct"
            elif side:
                upd["signal"] = "B"
                out.append((f, side, price, move))
            self._db().update_filing(f.id, **upd)
        return out

    def _price_at_0930(self, symbol: str) -> float | None:
        today = self._now().date()
        at = datetime.combine(today, RULE_A_TIME)
        bars = self.x.bars_1m(symbol, "NSE", today, today)
        return next((b[1] for b in bars if at <= b[0] < at + timedelta(minutes=15)), None)

    def _instrument(self, f, side: str, price: float, exit_day: date, cfg: dict) -> dict:
        """What to order for this signal, or ``{"skip": reason}``."""
        vehicle = cfg["vehicle"]
        if vehicle == "cash":
            if side == "SHORT":
                return {"skip": "cash_cannot_short"}
            qty = int(cfg["cash_per_trade_inr"] // price)
            if qty < 1:
                return {"skip": "price_above_amount"}
            return {
                "instrument": f.symbol,
                "exchange": "NSE",
                "product": "CNC",
                "action": "BUY",
                "quantity": qty,
            }
        kind = "FUT" if vehicle == "futures" else ("CE" if side == "LONG" else "PE")
        steps = None if vehicle == "futures" else cfg["itm_steps"]
        c = pick_contract(self.x.contracts(f.symbol, kind), exit_day, price, side, steps)
        lot = int(float((c or {}).get("lotsize") or 0))
        if lot < 1:
            return {"skip": "no_contract"}
        return {
            "instrument": c["symbol"],
            "exchange": "NFO",
            "product": "NRML",
            "action": "SELL" if vehicle == "futures" and side == "SHORT" else "BUY",
            "strike": c["strike"] if vehicle == "options" else None,
            "expiry": c["expiry"],
            "lot_size": lot,
            "quantity": lot * cfg["lots"],
        }

    def _enter(self, f, rule: str, side: str, price: float, move: float, cfg: dict) -> None:
        db, today = self._db(), self._now().date()
        exit_day = today
        for _ in range(HOLD_DAYS - 1):
            exit_day = self.x.next_trading_day(exit_day)
        row = {
            "mode": self.x.mode(),
            "trade_date": today.isoformat(),
            "seq_id": f.seq_id,
            "symbol": f.symbol,
            "rule": rule,
            "side": side,
            "move_pct": round(move, 4),
            "stock_entry": price,
            "vehicle": cfg["vehicle"],
            "exit_date": exit_day.isoformat(),
        }
        what = self._instrument(f, side, price, exit_day, cfg)
        skip = what.pop("skip", None)
        row.update(what)
        held = db.held_trades()
        if not skip:
            if self.paused():
                skip = "paused"
            elif any(h.symbol == f.symbol for h in held):
                skip = "already_open"
            elif len(held) >= cfg["max_open"]:
                skip = "max_open"
        if not skip:
            key = (row["instrument"], row["exchange"])
            q = self.x.quotes([key]).get(key) or {}
            lots = q["oi"] / row["lot_size"] if q.get("oi") and row.get("lot_size") else None
            row.update(
                entry_quote=q.get("ltp"),
                entry_bid=q.get("bid"),
                entry_ask=q.get("ask"),
                entry_oi_lots=None if lots is None else round(lots, 1),
            )
            if not q.get("ltp"):
                skip = "no_quote"
            elif cfg["vehicle"] == "options" and (lots or 0) < cfg["min_oi_lots"]:
                skip = "low_open_interest"
        if skip:
            db.record_trade(**row, status="skipped", fill=db.NONE_FILL, reason=skip)
            logger.info("results_gap: %s %s skipped: %s", f.symbol, side, skip)
            return
        # The row goes in first. If it cannot be written, or this signal already
        # has one, no order is sent.
        row_id = db.record_trade(**row, status="placing")
        if row_id is None:
            return
        res = self._send(row["instrument"], row["exchange"], row["product"], row["action"], what)
        oid = res.get("orderid")
        if res.get("status") != "success" or not oid:
            self._refused(row_id, row["instrument"], res.get("message"))
            return
        db.update_trade(row_id, status="placed", entry_order_id=str(oid))
        self._alert(
            f"{side} {f.symbol} after results (rule {rule}, gap {move:+.1f}%): "
            f"{row['action']} {row['quantity']} {row['instrument']}, exit by {row['exit_date']}."
        )
        self._settle_entry(next(h for h in db.held_trades() if h.id == row_id))

    def _send(self, symbol: str, exchange: str, product: str, action: str, what: dict) -> dict:
        try:
            return self.x.place(
                {
                    "symbol": symbol,
                    "exchange": exchange,
                    "product": product,
                    "action": action,
                    "quantity": what["quantity"],
                }
            )
        except Exception as e:
            logger.exception("results_gap: order raised for %s", symbol)
            return {"status": "error", "message": str(e)}

    def _refused(self, row_id: int, instrument: str, message) -> None:
        db = self._db()
        msg = str(message or "refused")[:250]
        db.update_trade(row_id, status="rejected", fill=db.PAPER_FILL, error_message=msg)
        self._alert(f"entry {instrument} was refused: {msg}")

    # ----- open trades ---------------------------------------------------- #
    def _settle_entry(self, r) -> None:
        """Ask the order book what became of an entry (#626)."""
        db = self._db()
        res = self.x.fill(r.entry_order_id) if r.entry_order_id else None
        st = (res or {}).get("status")
        if st == "filled":
            qty = res["qty"] if res.get("qty") is not None else r.quantity
            db.update_trade(
                r.id, status="open", entry_price=res["price"], entry_qty=qty, entry_at=self._utc()
            )
        elif st == "rejected":
            self._refused(r.id, r.instrument, res.get("message"))
        elif r.status == "placing" or r.trade_date < self._today():
            # No answer from the order book: OpenAlgo stopped mid-order, or the
            # order is from an earlier day. The position book decides.
            book = self._read_book(r)
            if book is None:
                self._alert(f"cannot tell whether {r.instrument} was filled.", f"entry{r.id}")
            elif book == 0:
                db.update_trade(r.id, status="unfilled", fill=db.NONE_FILL, reason="never_filled")
            else:
                db.update_trade(
                    r.id,
                    status="open",
                    entry_price=r.entry_quote,
                    entry_qty=min(abs(book), r.quantity),
                    entry_at=self._utc(),
                    error_message="entry price is the quote: the fill was not reported",
                )

    def _read_book(self, r) -> int | None:
        try:
            return self.x.book_qty(r.instrument, r.exchange, r.product)
        except Exception:
            logger.exception("results_gap: position book read raised")
            return None

    def _manage_open(self) -> None:
        db = self._db()
        for r in db.held_trades():
            if r.status in ("placing", "placed"):
                self._settle_entry(r)
        held = [r for r in db.held_trades() if r.status == "open"]
        if not held:
            return
        quotes = self.x.quotes(
            sorted({(r.symbol, "NSE") for r in held} | {(r.instrument, r.exchange) for r in held})
        )
        cfg = self.x.config()
        for r in held:
            price = (quotes.get((r.symbol, "NSE")) or {}).get("ltp")
            if price:
                self.prices[r.symbol] = price
            if r.exit_order_id and not self._exit_unfilled(r):
                continue
            reason = r.exit_pending or self._exit_reason(r, price, cfg)
            if reason:
                quote = (quotes.get((r.instrument, r.exchange)) or {}).get("ltp")
                self._exit(r, reason, price, quote)

    def _exit_reason(self, r, price: float | None, cfg: dict) -> str | None:
        now = self._now()
        today, t = now.date().isoformat(), now.time()
        if r.exit_date < today:
            return "late"
        if r.exit_date == today and t >= EXIT_TIME:
            return "day3"
        if not price:
            return None
        move = stock_move_pct(r.side, r.stock_entry, price)
        if cfg["stop_pct"] and move <= -cfg["stop_pct"]:
            return "stop"
        if r.trade_date == today and t >= DAY1_CUT_TIME:
            if cfg["day1_cut_pct"] and move <= -cfg["day1_cut_pct"]:
                return "day1_cut"
        return None

    def _exit(self, r, reason: str, price: float | None, quote: float | None) -> None:
        db, now = self._db(), self._now()
        if r.exit_pending is None:
            db.update_trade(r.id, exit_pending=reason, exit_reason=reason, stock_exit=price)
            r.exit_reason = reason
        if r.exchange == "NSE" and now.time() >= CASH_END:
            return  # the share market is closed to market orders; sent next morning
        last = self._exit_tried.get(r.id)
        if last and now - last < EXIT_RETRY:
            return
        if self.x.mode() != r.mode:
            self._alert(
                f"{r.instrument} was opened in {r.mode} and needs an exit ({reason}), but the "
                f"strategy is now set to {self.x.mode()}. Switch it back.",
                f"mode{r.id}",
            )
            return
        qty = r.entry_qty
        if r.exchange != "NSE":
            # A delivery sale can never open a short, so cash skips this check: the
            # shares move from positions to holdings overnight.
            book = self._read_book(r)
            if book is not None:
                mine = book if r.action == "BUY" else -book
                if mine <= 0:
                    db.update_trade(
                        r.id, status="error", error_message="position book is flat: no exit sent"
                    )
                    self._alert(f"{r.instrument} is not in the position book. No exit was sent.")
                    return
                qty = min(qty, mine)
        self._exit_tried[r.id] = now
        action = "SELL" if r.action == "BUY" else "BUY"
        for attempt in range(2):  # at 15:14 a share sale has no later chance today
            res = self._send(r.instrument, r.exchange, r.product, action, {"quantity": qty})
            oid = res.get("orderid")
            if res.get("status") == "success" and oid:
                break
            if attempt == 0:
                self.x.sleep(3)
        else:
            msg = str(res.get("message") or "refused")[:250]
            db.update_trade(r.id, error_message=f"exit refused: {msg}"[:255])
            self._alert(f"EXIT {r.instrument} was refused: {msg}. Retrying.", f"exit{r.id}")
            return
        sent = {"exit_order_id": str(oid), "exit_order_date": self._today(), "exit_quote": quote}
        db.update_trade(r.id, **sent)
        for k, v in sent.items():
            setattr(r, k, v)
        self._exit_unfilled(r)

    def _exit_unfilled(self, r) -> bool:
        """Settle a sent exit. True when it is certain the exit did NOT happen and a
        new one is needed."""
        db = self._db()
        res = self.x.fill(r.exit_order_id)
        st = (res or {}).get("status")
        if st == "filled":
            px, qty = res["price"], r.entry_qty
            net_fields = {
                "status": "closed",
                "exit_price": px,
                "exit_at": self._utc(),
                "exit_pending": None,
                "charges_inr": round_trip_charges(r.vehicle, r.action, r.entry_price, px, qty),
            }
            db.update_trade(r.id, **net_fields)
            for k, v in net_fields.items():
                setattr(r, k, v)
            self._exit_tried.pop(r.id, None)
            self._alert(
                f"closed {r.instrument} ({r.exit_reason or 'exit'}): "
                f"Rs {db.net_pnl_of_row(r):,.0f} after charges."
            )
            return False
        if st == "rejected":
            msg = str(res.get("message") or "")[:200]
            db.update_trade(r.id, exit_order_id=None, error_message=f"exit rejected: {msg}")
            self._alert(f"EXIT {r.instrument} was rejected: {msg}. Retrying.", f"exit{r.id}")
            r.exit_order_id = None
            return True
        # Still working, or unreadable. Only an earlier day's order is given up on:
        # day orders lapse at the close, and the position book is checked again first.
        if r.exit_order_date < self._today():
            db.update_trade(r.id, exit_order_id=None)
            r.exit_order_id = None
            return True
        return False

    # ----- 15:45 ---------------------------------------------------------- #
    def run_eod_summary(self) -> dict:
        db, tds = self._db(), self._today()
        if not self.x.is_trading_day(self._now().date()):
            return {"status": "not_trading_day"}
        with self._lock:
            for r in db.held_trades():
                if r.status in ("placing", "placed"):
                    self._settle_entry(r)
                elif r.exit_order_id:
                    self._exit_unfilled(r)
        rows = [r for r in db.recent_trades(200) if r.trade_date == tds]
        closed = [r for r in db.real_closed_rows() if self._ist_date(r.exit_at) == tds]
        held = db.held_trades()
        summary = {
            "filings": len(db.filings(tds, limit=500)),
            "entered": sum(1 for r in rows if r.fill == db.REAL_FILL),
            "skipped": sum(1 for r in rows if r.status == "skipped"),
            "refused": sum(1 for r in rows if r.fill == db.PAPER_FILL),
            "closed": len(closed),
            "net_pnl": round(sum(db.net_pnl_of_row(r) for r in closed), 2),
            "open": len(held),
            "exits_owed": sum(1 for r in held if r.exit_pending),
        }
        db.update_day(tds, summary_json=json.dumps(summary))
        if rows or closed or held:
            owed = summary["exits_owed"]
            self._alert(
                f"{tds}: {summary['entered']} entered, {summary['closed']} closed "
                f"(Rs {summary['net_pnl']:,.0f}), {summary['skipped']} skipped, "
                f"{summary['open']} open."
                + (f" {owed} exit(s) still owed, sent next morning." if owed else "")
            )
        return summary

    @staticmethod
    def _ist_date(at: datetime | None) -> str | None:
        return at.replace(tzinfo=UTC).astimezone(_IST).date().isoformat() if at else None

    # ----- status --------------------------------------------------------- #
    def get_status(self) -> dict:
        db, tds = self._db(), self._today()
        held = []
        for r in db.held_trades():
            price = self.prices.get(r.symbol)
            move = stock_move_pct(r.side, r.stock_entry, price) if price else None
            held.append(
                {
                    **db.trade_to_dict(r),
                    "stock_ltp": price,
                    "stock_move_pct": None if move is None else round(move, 2),
                }
            )
        return {
            "strategy": STRATEGY_NAME,
            "trade_date": tds,
            "mode": self.x.mode(),
            "paused": self.paused(),
            "config": self.x.config(),
            "day": db.day_to_dict(db.get_day(tds)),
            "filings": [db.filing_to_dict(f) for f in db.filings(tds)],
            "positions": held,
            "last_tick_at": self.last_tick_at.isoformat() if self.last_tick_at else None,
        }

    def register_jobs(self, scheduler) -> None:
        when = {
            "trigger": "cron",
            "day_of_week": "mon-fri",
            "timezone": "Asia/Kolkata",
            "replace_existing": True,
        }
        scheduler.add_job(
            _arm_job,
            id="results_gap_arm",
            name="Results gap: read filings (09:20)",
            hour=9,
            minute=20,
            **when,
        )
        scheduler.add_job(
            _tick_job,
            id="results_gap_tick",
            name="Results gap: entries and exits (every minute)",
            hour="9-15",
            minute="*",
            second=2,
            **when,
        )
        scheduler.add_job(
            _summary_job,
            id="results_gap_eod_summary",
            name="Results gap: day summary (15:45)",
            hour=15,
            minute=45,
            **when,
        )


_SINGLETON: ResultsGapService | None = None


def get_service() -> ResultsGapService | None:
    return _SINGLETON


def _run(method: str) -> None:
    if _SINGLETON is not None:
        try:
            getattr(_SINGLETON, method)()
        except Exception:
            logger.exception("results_gap: %s raised", method)


def _arm_job() -> None:
    _run("arm")


def _tick_job() -> None:
    _run("tick")


def _summary_job() -> None:
    _run("run_eod_summary")


def init_results_gap_service() -> ResultsGapService:
    """Build the service and register its jobs. Orders go to the sandbox book until
    the /strategies toggle says live."""
    global _SINGLETON
    from database.results_gap_db import init_db
    from services.historify_scheduler_service import get_historify_scheduler

    init_db()
    _SINGLETON = ResultsGapService()
    _SINGLETON.register_jobs(get_historify_scheduler().scheduler)
    return _SINGLETON
