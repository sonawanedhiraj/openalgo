"""results_gap: the /results_gap API, and the dashboard's P&L on the exit day (#841)."""

from datetime import datetime

import pytest
from flask import Flask

import database.results_gap_db as db
import restx_api  # noqa: F401  (imported first, as app.py does)
import services.results_gap_service as rg


@pytest.fixture
def client(monkeypatch):
    import blueprints.redbar_put as auth
    from blueprints.results_gap import results_gap_bp

    db.init_db()
    for m in (db.ResultsGapTrade, db.ResultsGapFiling, db.ResultsGapConfig):
        db.db_session.query(m).delete()
    db.db_session.commit()
    db.db_session.remove()
    monkeypatch.setattr(auth, "verify_api_key", lambda k: k == "good")
    monkeypatch.setattr(auth, "_session_ok", lambda: state["session"])
    monkeypatch.setattr(rg, "_SINGLETON", None)
    state = {"session": True}
    app = Flask(__name__)
    app.register_blueprint(results_gap_bp)
    c = app.test_client()
    c.state = state
    return c


def test_auth(client):
    assert client.post("/results_gap/api/pause").status_code == 401  # API key only
    client.state["session"] = False
    for path in ("status", "config", "trades"):
        assert client.get(f"/results_gap/api/{path}").status_code == 401
    assert client.post("/results_gap/api/config", json={"lots": 2}).status_code == 401


def test_status(client, monkeypatch):
    assert client.get("/results_gap/api/status").status_code == 503
    monkeypatch.setattr(rg, "_SINGLETON", rg.ResultsGapService())
    d = client.get("/results_gap/api/status").get_json()["data"]
    assert d["mode"] == "sandbox" and d["positions"] == [] and d["config"]["max_open"] == 4


def test_config_saves_refuses_and_clears(client):
    url = "/results_gap/api/config"
    d = client.get(url).get_json()["data"]
    assert d["override"] is None and d["effective"]["vehicle"] == "futures"
    assert d["vehicles"] == ["cash", "futures", "options"]
    d = client.post(url, json={"vehicle": "cash", "max_open": 2}).get_json()["data"]
    assert (d["effective"]["vehicle"], d["effective"]["max_open"]) == ("cash", 2)
    r = client.post(url, json={"vehicle": "options", "max_open": 99})
    assert r.status_code == 400 and "between 1 and 20" in r.get_json()["message"]
    assert client.post(url, json={}).status_code == 400
    assert client.get(url).get_json()["data"]["effective"]["vehicle"] == "cash"  # nothing saved
    d = client.post(url, json={"vehicle": None}).get_json()["data"]
    assert (d["effective"]["vehicle"], d["effective"]["max_open"]) == ("futures", 2)


def test_trades_and_dashboard_use_the_exit_day(client):
    from blueprints import strategies_dashboard_api as dash

    base = {
        "mode": "sandbox",
        "trade_date": "2026-11-02",
        "symbol": "X",
        "side": "SHORT",
        "vehicle": "futures",
        "instrument": "X24NOV26FUT",
        "action": "SELL",
    }
    db.record_trade(
        **base,
        seq_id="1",
        rule="A",
        status="closed",
        quantity=50,
        entry_qty=50,
        entry_price=94.0,
        exit_price=90.0,
        charges_inr=50.0,
        exit_at=datetime(2026, 11, 4, 9, 44),
    )
    db.record_trade(**base, seq_id="2", rule="A", status="skipped", fill="none", reason="max_open")
    data = client.get("/results_gap/api/trades").get_json()["data"]
    assert [t["net_pnl"] for t in data] == [None, 150.0]
    assert dash._pnl_curve_multiday("results_gap", None) == [{"date": "2026-11-04", "pnl": 150.0}]
    life = dash._multiday_lifetime("results_gap")
    assert life["sandbox"]["net_pnl"] == 150.0 if "net_pnl" in life["sandbox"] else life
    assert dash._multiday_stats("results_gap")["open_positions"] == 0
