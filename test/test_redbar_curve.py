"""redbar_put: settling exits a sleeping PC missed, and the intra-hold curve (#806)."""

from datetime import datetime, timedelta, timezone

import pytest

import database.redbar_put_db as rdb
import restx_api  # noqa: F401  (imported first, as app.py does)
from services import redbar_curve as rc
from services.redbar_put_service import RedbarPutService

IST = timezone(timedelta(hours=5, minutes=30))
DAY = "2026-12-18"
MONDAY = datetime(2026, 12, 21, 9, 0, tzinfo=IST)
ENTRY = 9 * 60 + 25


@pytest.fixture(autouse=True)
def _tables():
    rdb.init_db()
    for m in (rdb.RedbarTrade, rdb.RedbarDay, rdb.RedbarConfig, rdb.RedbarCurve):
        rdb.db_session.query(m).delete()
    rdb.db_session.commit()
    rdb.db_session.remove()
    yield


def _row(**kw):
    """Short AAA at 100: stop 102, target 96, risk 2. Put bought at 10 x 500."""
    return rdb.record_trade(
        **{
            "mode": "sandbox",
            "trade_date": DAY,
            "symbol": "AAA",
            "opt_symbol": "AAA105PE",
            "stock_entry": 100.0,
            "stock_stop": 102.0,
            "stock_target": 96.0,
            "risk": 2.0,
            "lot_size": 500,
            "quantity": 500,
            "entry_price": 10.0,
            "entry_qty": 500,
            "entry_at": datetime(2026, 12, 18, 3, 55, 20),
            "status": "open",
            "fill": "real",
            **kw,
        }
    )


def _bar(o, h=None, low=None, c=None):
    return {
        "open": float(o),
        "high": float(o if h is None else h),
        "low": float(o if low is None else low),
        "close": float(o if c is None else c),
    }


def _bars(stock=None, opt=None):
    """Flat stock at 100 and put at 10 all session, with overrides by minute."""
    s = {m: _bar(100) for m in range(555, 930)} | (stock or {})
    o = {m: _bar(10) for m in range(555, 930)} | (opt or {})
    return lambda sym, d, ex: s if ex == "NSE" else o


def _settle(bars, now=MONDAY, be=1.0):
    notes = []
    return rc.settle_unclosed(now, lambda d: be, notes.append, bars), notes


def test_settles_at_1514_open_when_no_rule_fired():
    i = _row()
    changed, notes = _settle(_bars(opt={914: _bar(8, c=3)}))
    r = rdb.get_trade(i)
    assert changed == [DAY] and len(notes) == 1
    assert (r.status, r.exit_reason, r.exit_price) == ("closed", "time", 8.0)
    assert r.gross_pnl == -1000.0 and r.net_pnl < r.gross_pnl
    assert r.exit_at == datetime(2026, 12, 18, 9, 44)
    assert _settle(_bars())[0] == []  # idempotent


@pytest.mark.parametrize(
    ("stock", "reason", "minute"),
    [
        ({700: _bar(100, h=102.5)}, "sl", 700),
        ({700: _bar(98, low=95.5)}, "tgt", 700),
        ({700: _bar(98.5, low=97.9), 710: _bar(99, h=100.1)}, "be", 710),
        ({700: _bar(100, h=102.5, low=95)}, "sl", 700),  # both in one bar: the worse case
        ({560: _bar(100, h=105)}, "time", 914),  # before the entry
    ],
)
def test_replays_the_strategy_rules(stock, reason, minute):
    i = _row()
    if minute == 710:
        # the flat 100 bars in between would already hit breakeven
        stock = stock | {m: _bar(99) for m in range(701, 710)}
    _settle(_bars(stock=stock, opt={minute: _bar(12)}))
    r = rdb.get_trade(i)
    assert (r.exit_reason, r.exit_price) == (reason, 12.0)


def test_leaves_rows_it_must_not_touch():
    live, pending = _row(mode="live"), _row(exit_order_id="X1")
    changed, notes = _settle(_bars())
    assert changed == []
    assert len(notes) == 1 and "LIVE" in notes[0]
    assert {rdb.get_trade(i).status for i in (live, pending)} == {"open"}


def test_missing_bars_or_running_session_leave_the_row_open():
    i = _row()
    _settle(lambda *a: {})
    _settle(_bars(), now=datetime(2026, 12, 18, 14, 0, tzinfo=IST))
    assert rdb.get_trade(i).status == "open"
    _settle(_bars(), now=datetime(2026, 12, 18, 15, 35, tzinfo=IST))
    assert rdb.get_trade(i).status == "closed"


def test_daily_reset_settles_refreshes_summary_and_stores_curve(monkeypatch):
    _row()
    rdb.upsert_day(DAY, config_json='{"be_at_r": 1}', summary_json='{"still_open": 1}')
    monkeypatch.setattr(rc, "fetch_bars", _bars())
    svc = RedbarPutService(
        now=lambda: MONDAY, notifier=lambda m: None, config_reader=dict, start_threads=False
    )
    svc.run_daily_reset()
    s = rdb.day_to_dict(rdb.get_day(DAY))["summary"]
    assert s["still_open"] == 0 and s["closed"] == 1
    assert rdb.get_curve(DAY)["trades"][0]["symbol"] == "AAA"


def test_curve_ends_on_the_journal_and_continues_as_held():
    _row(
        status="closed",
        exit_price=14.0,
        gross_pnl=2000.0,
        exit_reason="tgt",
        exit_at=datetime(2026, 12, 18, 4, 50),  # 10:20
    )
    c = rc.build_curve(DAY, MONDAY, _bars(opt={600: _bar(10, c=11), 913: _bar(9)}))
    t = c["trades"][0]
    assert t["points"][0] == [ENTRY, 0.0] and t["points"][-1] == [620, 2000.0]
    assert [601, 500.0] in t["points"]
    assert t["held"][0] == [620, 2000.0] and t["held"][-1] == [914, -500.0]
    assert c["portfolio"][-1] == [620, 2000.0]
    # stored: served without the broker from now on
    assert rc.build_curve(DAY, MONDAY, lambda *a: {}) == rdb.get_curve(DAY)


def test_portfolio_keeps_the_booked_pnl_of_an_exited_trade():
    assert rc._portfolio(
        [{"points": [[1, 0.0], [2, 50.0]]}, {"points": [[1, 0.0], [3, -20.0]]}]
    ) == [[1, 0.0], [2, 50.0], [3, 30.0]]


def test_incomplete_curve_is_not_stored():
    _row()
    c = rc.build_curve(DAY, MONDAY, lambda *a: {})
    assert c["trades"][0]["available"] is False
    assert rdb.get_curve(DAY) is None


def test_capital_is_the_premium_paid():
    assert rdb.trade_to_dict(rdb.get_trade(_row()))["margin_inr"] == 5000.0
    assert rdb.trade_to_dict(rdb.get_trade(_row(fill="paper")))["margin_inr"] is None


def test_pnl_curve_endpoint(monkeypatch):
    from flask import Flask

    import blueprints.redbar_put as bp

    app = Flask(__name__)
    app.register_blueprint(bp.redbar_put_bp)
    c = app.test_client()
    monkeypatch.setattr(bp, "_session_ok", lambda: False)
    assert c.get("/redbar_put/api/pnl_curve").status_code == 401
    monkeypatch.setattr(bp, "_session_ok", lambda: True)
    assert c.get("/redbar_put/api/pnl_curve").get_json()["data"] == {"dates": [], "curve": None}
    _row()
    monkeypatch.setattr(rc, "fetch_bars", _bars())
    data = c.get("/redbar_put/api/pnl_curve").get_json()["data"]
    assert data["dates"] == [DAY] and data["curve"]["date"] == DAY
    assert c.get("/redbar_put/api/pnl_curve?date=2026-01-01").status_code == 404
