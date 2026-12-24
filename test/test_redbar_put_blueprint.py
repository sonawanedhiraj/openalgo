"""redbar_put: the /redbar_put API (auth, config roundtrip, trades/days reads),
the saved config reaching the arm, and the order-placement seam (strategy
mode_key, MIS, NFO)."""

from datetime import datetime, timedelta, timezone

import pytest
from flask import Flask

import database.redbar_put_db as rdb
import restx_api  # noqa: F401  (imported first, as app.py does)
import services.redbar_put_service as svc_mod
from services.redbar_put_service import (
    STRATEGY_NAME,
    RedbarPutService,
    production_config_reader,
)

IST = timezone(timedelta(hours=5, minutes=30))


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    for k in svc_mod.ENV_SEEDS.values():
        monkeypatch.delenv(k, raising=False)
    rdb.init_db()
    for m in (rdb.RedbarConfig, rdb.RedbarTrade, rdb.RedbarDay):
        rdb.db_session.query(m).delete()
    rdb.db_session.commit()
    rdb.db_session.remove()
    yield


@pytest.fixture
def client(monkeypatch):
    import blueprints.redbar_put as bp_mod

    state = {"key_ok": False, "session_ok": False}
    monkeypatch.setattr(bp_mod, "verify_api_key", lambda k: state["key_ok"] and k == "good")
    monkeypatch.setattr(bp_mod, "_session_ok", lambda: state["session_ok"])
    monkeypatch.setattr(svc_mod, "_SINGLETON", None)
    app = Flask(__name__)
    app.register_blueprint(bp_mod.redbar_put_bp)
    return app.test_client(), state


def test_endpoints_require_auth(client):
    c, _ = client
    for path in ("/redbar_put/api/config", "/redbar_put/api/trades", "/redbar_put/api/days"):
        assert c.get(path).status_code == 401
    assert c.post("/redbar_put/api/pause").status_code == 401


def test_status_503_without_service(client):
    c, state = client
    state["session_ok"] = True
    assert c.get("/redbar_put/api/status").status_code == 503


def test_config_roundtrip_and_refusal(client):
    c, state = client
    state["session_ok"] = True
    d = c.get("/redbar_put/api/config").get_json()["data"]
    assert d["override"] is None and d["effective"]["max_trades"] == 5
    assert d["bounds"]["max_trades"] == {"min": 1, "max": 20, "integer": True}
    assert d["applies_at"] == "next 09:20:20 IST arm"
    r = c.post("/redbar_put/api/config", json={"max_trades": 3, "min_body_pct": 1.2})
    d = r.get_json()["data"]
    assert r.status_code == 200 and d["effective"]["max_trades"] == 3
    assert d["sources"]["min_body_pct"] == "ui" and d["override"]["updated_by"] == "ui"
    bad = c.post("/redbar_put/api/config", json={"lots": 50})
    assert bad.status_code == 400 and "lots must be between 1 and 10" in bad.get_json()["message"]
    assert production_config_reader()["lots"] == 1


def test_trades_and_days_reads(client):
    c, state = client
    state["session_ok"] = True
    rdb.record_trade(
        mode="sandbox",
        trade_date="2026-12-02",
        symbol="AAA",
        status="skipped",
        fill="none",
        reason="max_trades",
    )
    rdb.upsert_day("2026-12-02", red_share=0.6, tradeable=1, config_json='{"max_trades": 5}')
    rows = c.get("/redbar_put/api/trades?date=2026-12-02").get_json()["data"]
    assert rows[0]["reason"] == "max_trades" and rows[0]["net_pnl"] is None
    days = c.get("/redbar_put/api/days").get_json()["data"]
    assert days[0]["tradeable"] is True and days[0]["config"] == {"max_trades": 5}


def test_trade_capital_is_the_premium_paid_on_real_fills_only(client):
    c, state = client
    state["session_ok"] = True
    common = {"mode": "sandbox", "trade_date": "2026-12-18", "quantity": 6150}
    rdb.record_trade(
        symbol="FILLED", status="closed", fill="real", entry_price=5.23, entry_qty=6150, **common
    )
    rdb.record_trade(symbol="PENDING", status="placed", fill="real", **common)
    rdb.record_trade(
        symbol="PAPER", status="rejected", fill="paper", entry_price=5.23, entry_qty=6150, **common
    )
    rows = c.get("/redbar_put/api/trades?date=2026-12-18").get_json()["data"]
    assert {r["symbol"]: r["capital_inr"] for r in rows} == {
        "FILLED": 32164.5,
        "PENDING": None,
        "PAPER": None,
    }


def test_arm_runs_with_the_saved_config():
    rdb.save_config({"min_body_pct": 2.0, "max_trades": 2})
    now = datetime(2026, 12, 2, 9, 20, 20, tzinfo=IST)
    bars = {
        "AAA": [(datetime(2026, 12, 2, 9, 15), 100.0, 101.0, 98.0, 98.5, 1)],  # -1.5%: below 2.0
    }
    svc = RedbarPutService(
        universe_provider=lambda: ["AAA"],
        bars_provider=lambda s, d: bars.get(s, []),
        history_bars=lambda s, d: [],
        nifty_closes=lambda d: [100.0] * 30,
        quote_batch=lambda k: {},
        put_candidates=lambda s: [],
        order_placer=lambda o: {},
        fill_reader=lambda oid: None,
        book_qty=lambda s, e: None,
        mode_resolver=lambda: "sandbox",
        notifier=lambda m: None,
        trading_day_checker=lambda d: True,
        month_net_reader=lambda m: 0.0,
        now=lambda: now,
        sleep=lambda s: None,
        start_threads=False,
    )
    res = svc.arm()
    assert svc.day["config"]["max_trades"] == 2
    assert res["skip_reason"] == "no_qualifiers"


def test_order_placer_routes_with_strategy_mode_key(monkeypatch):
    import services.place_order_service as pos

    seen = {}

    def fake_place_order(payload, api_key=None, mode_key=None):
        seen.update(payload=payload, mode_key=mode_key)
        return True, {"status": "success", "orderid": "S1"}, 200

    monkeypatch.setattr(pos, "place_order", fake_place_order)
    monkeypatch.setattr(svc_mod, "_api_key", lambda: "k")
    res = svc_mod.production_order_placer(
        {"symbol": "SBIN26DEC800PE", "exchange": "NFO", "action": "BUY", "quantity": 750}
    )
    assert res["orderid"] == "S1"
    assert seen["mode_key"] == STRATEGY_NAME
    p = seen["payload"]
    assert p["product"] == "MIS" and p["pricetype"] == "MARKET" and p["exchange"] == "NFO"
    assert p["quantity"] == "750" and p["strategy"] == STRATEGY_NAME
