import secrets

from flask import Flask
from flask_wtf.csrf import CSRFProtect

from strategies.r136.guide import describe
from strategies.r136.runner import initial
from strategies.r136.settings import DEFAULTS
from strategies.r136.web import register


def test_guide_uses_saved_rules():
    settings = {
        **DEFAULTS,
        "opening_minutes": 7,
        "short_gap": 0.021,
        "recovery_minutes": 19,
        "exit_minute": 320,
        "retain": 0.6,
        "short_target": 0.095,
    }
    g = describe(settings, "sandbox")
    assert g["entries"][0]["title"].startswith("09:22")
    assert "2.1%" in g["entries"][0]["text"]
    assert "09:34" in g["entries"][2]["title"]
    assert "60%" in g["details"][-1]["text"]
    assert "14:35" in g["details"][-2]["text"]
    assert "9.5%" in g["details"][-2]["text"]


def test_dashboard_matches_controls(tmp_path, monkeypatch):
    from blueprints.strategies_dashboard_api import strategies_dashboard_bp
    from strategies.r136 import broker

    monkeypatch.setattr("utils.session.is_session_valid", lambda: True)
    monkeypatch.setattr(broker, "effective", lambda: "sandbox")
    app = Flask(__name__)
    app.secret_key = secrets.token_hex(32)
    CSRFProtect(app)
    book = register(app, tmp_path / "guide.db")
    app.register_blueprint(strategies_dashboard_bp)
    client = app.test_client()
    for route in ["sandbox", "live"]:
        if route == "live":

            def switch(root):
                root.update(route="live", live=initial())
                root["live"]["settings"].update(mode="Adaptive monthly", pause_at=0.18)

            book.access(switch)
        response = client.get("/strategies/api/r136")
        assert response.status_code == 200
        data = response.json["data"]
        assert data["console_url"] == "/r136/"
        guide = data["guide"]
        page = client.get("/r136/").text
        assert guide["summary"] in page
        assert all(e["title"] in page for e in guide["entries"])
        assert ("Pause entries at 18%" in page) == (route == "live")
        assert ("Sandbox fills" in page) == (route == "sandbox")
