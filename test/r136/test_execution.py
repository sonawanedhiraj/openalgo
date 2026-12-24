"""No live network requests or external strategy-mode writes."""

import secrets
from contextlib import nullcontext
from datetime import datetime
from types import SimpleNamespace

import pytest
from flask import Flask

from strategies.r136 import broker, live, routing, runner
from strategies.r136.web import register


class Feed:
    def execute(self, sql, params):
        start, end = [(x % 86400 - 13500) // 60 for x in params[1:]]
        self.rows = [(m, 100, 100.1, 99.9, 100, 100000) for m in range(start, end)]
        return self

    def fetchall(self):
        return self.rows


class Fake:
    def __init__(self):
        self.sent = []
        self.net = 0
        self.fill = None

    def submit(self, p):
        self.sent.append(p.copy())
        return str(len(self.sent))

    def result(self, p):
        return self.fill

    def position(self, symbol):
        return self.net


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setattr(broker, "blocked", lambda: False)
    monkeypatch.setattr(broker, "effective", lambda: "live")
    monkeypatch.setattr(
        runner, "scan", lambda *args: {"symbol": "TEST", "side": "short", "stage": 5, "level": 1}
    )
    book = runner.Book(tmp_path / "orders.db")
    api = Fake()

    def step(h, m, sec=0):
        live.run(
            runner.Book(book.path),
            lambda: nullcontext(Feed()),
            datetime(2026, 12, 21, h, m, sec),
            api,
        )
        return routing.selected(book.access())

    return book, api, step


def enable(book):
    def arm(root):
        root.update(route="live", live=runner.initial())
        root["live"]["enabled"] = True

    book.access(arm)


def test_sandbox_by_default(setup):
    book, api, step = setup
    book.access(lambda s: s.update(enabled=True))
    step(9, 20)
    assert step(9, 22)["current"]["fill"]["left"] == 2500
    assert not api.sent


def test_live_partial_and_flatten(setup):
    book, api, step = setup
    enable(book)
    step(9, 20)
    step(9, 21)
    step(9, 21, 20)
    assert len(api.sent) == 1 and api.sent[0]["action"] == "SELL"
    api.net = -300
    api.fill = (300, 30000)
    assert step(9, 21, 40)["current"]["fill"]["left"] == 300
    book.access(lambda s: s["live"].update(enabled=False))
    step(9, 22)
    assert len(api.sent) == 1
    step(14, 30)
    assert api.sent[1]["qty"] == 300 and api.sent[1]["action"] == "BUY"
    api.net = 0
    api.fill = (300, 29400)
    s = step(14, 30, 20)
    assert s["current"] is None
    assert 0 < s["history"][0]["net"] < 600
    assert book.access()["account"]["cash"] == 500000
    assert len(api.sent) == 2


def test_rejected_entry(setup):
    book, api, step = setup
    enable(book)
    step(9, 21)
    api.fill = (0, 0)
    assert step(9, 21, 20)["current"] is None
    step(9, 22)
    assert len(api.sent) == 1


def test_uncertain_ack_never_retries(setup, monkeypatch):
    book, api, step = setup
    enable(book)

    def fail(p):
        api.sent.append(p)
        raise TimeoutError

    monkeypatch.setattr(api, "submit", fail)
    step(9, 21)
    assert "Unconfirmed" in step(9, 22)["status"]
    assert len(api.sent) == 1


def test_analyze_disarms(setup, monkeypatch):
    book, api, step = setup
    enable(book)
    monkeypatch.setattr(broker, "effective", lambda: "sandbox")
    assert not step(9, 21)["enabled"]
    assert not api.sent


def test_mode_guard_and_return(tmp_path, monkeypatch):
    from services import strategy_mode_service as modes

    app = Flask(__name__)
    app.secret_key = secrets.token_hex(32)
    book = register(app, tmp_path / "panel.db")
    monkeypatch.setattr(modes, "_apply_mode", lambda *a: modes.FlipOutcome(True, "r136", a[1]))
    with app.app_context():
        assert modes.flip_mode("r136", "live").accepted
        assert not book.access()["live"]["enabled"]
        book.access(lambda s: s["live"].update(current={"pending": True}))
        assert not modes.flip_mode("r136", "sandbox").accepted
        book.access(lambda s: s["live"].update(current=None))
        assert modes.flip_mode("r136", "sandbox").accepted
        assert book.access()["route"] == "sandbox"


def test_local_host_never_offers_live(tmp_path):
    app = Flask(__name__)
    register(app, tmp_path / "paper.db", local=True)
    assert (
        app.test_client()
        .post("http://127.0.0.1/r136/execution", data={"target": "live", "confirm": "LIVE"})
        .status_code
        == 404
    )


def test_second_rejection_still_exits(setup):
    book, api, step = setup
    enable(book)
    step(9, 21)
    api.net = -200
    api.fill = (200, 20000)
    step(9, 21, 20)
    step(9, 22)
    api.fill = (0, 0)
    assert step(9, 22, 20)["current"]["fill"]["left"] == 200
    step(14, 30)
    assert api.sent[-1]["qty"] == 200 and api.sent[-1]["action"] == "BUY"


def test_integrated_ui(tmp_path, monkeypatch):
    import re

    from flask_wtf.csrf import CSRFProtect

    from services import strategy_mode_service as modes
    from strategies.r136.settings import DEFAULTS

    app = Flask(__name__)
    app.secret_key = secrets.token_hex(32)
    CSRFProtect(app)
    monkeypatch.setattr("utils.session.is_session_valid", lambda: True)
    monkeypatch.setattr(modes, "_apply_mode", lambda *a: modes.FlipOutcome(True, "r136", a[1]))
    monkeypatch.setattr(broker, "effective", lambda: "live")
    book = register(app, tmp_path / "panel.db")
    client = app.test_client()
    page = client.get("/r136/").text
    assert "Switch to Live" in page
    token = re.search('name="csrf_token" value="([^"]+)"', page)[1]
    data = {"csrf_token": token, "target": "live"}
    assert client.post("/r136/execution", data=data).status_code == 400
    assert client.post("/r136/execution", data=dict(data, confirm="LIVE")).status_code == 303
    assert "Switch to Sandbox" in client.get("/r136/").text
    assert not book.access()["live"]["enabled"]
    settings = dict(DEFAULTS, csrf_token=token, revision=1, route="live", enabled="on")
    assert client.post("/r136/", data=settings).status_code == 400
    assert client.post("/r136/", data=dict(settings, confirm="LIVE")).status_code == 303
    assert book.access()["live"]["enabled"]
    assert client.post("/r136/execution", data=dict(data, target="sandbox")).status_code == 303
    assert not book.access()["live"]["enabled"]
    assert client.post("/r136/", data=dict(settings, confirm="LIVE")).status_code == 400
    assert client.get("/r136/status").json["route"] == "sandbox"


def test_broker_partial_cancel(monkeypatch):
    import sys

    api = broker.Broker()
    monkeypatch.setattr(api, "key", lambda: "dummy")
    monkeypatch.setattr(broker, "effective", lambda: "live")
    order = {"orderid": "12", "action": "SELL", "symbol": "EQ", "product": "MIS", "exchange": "NSE"}
    monkeypatch.setitem(
        sys.modules,
        "services.orderstatus_service",
        SimpleNamespace(
            get_order_status=lambda *a, **kw: (
                True,
                {"data": dict(order, order_status="cancelled")},
                200,
            )
        ),
    )
    trades = [
        dict(order, quantity=2, average_price=100),
        dict(order, quantity=4, average_price=105),
    ]
    monkeypatch.setitem(
        sys.modules,
        "services.tradebook_service",
        SimpleNamespace(get_tradebook=lambda **kw: (True, {"data": trades}, 200)),
    )
    assert api.result({"id": "12", "symbol": "EQ", "action": "SELL", "qty": 10}) == (6, 620)


def test_no_order_when_position_differs(setup):
    book, api, step = setup
    enable(book)
    api.net = 100
    assert "mismatch" in step(9, 21)["status"]
    assert not api.sent
