"""Dhan data token via TOTP (issue #804). No network."""

import base64
import json
import logging
from datetime import datetime, timedelta

import pyotp
import pytest
from flask import Flask

from database import broker_login_credentials_db as creds_db
from database import broker_totp_db as totp_db
from database import dhan_token_db
from services import dhan_options_client as dc
from services import dhan_token_service as svc

SECRET = "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP"  # pragma: allowlist secret
CLIENT = "1100000000"
PIN = "482913"


def _jwt(hours: float) -> str:
    def b64(d):
        return base64.urlsafe_b64encode(json.dumps(d).encode()).decode().rstrip("=")

    exp = int((datetime.now() + timedelta(hours=hours)).timestamp())
    return f"{b64({'alg': 'HS512'})}.{b64({'dhanClientId': CLIENT, 'exp': exp})}.sig{hours}"


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    svc.init_tables()
    monkeypatch.setenv("DHAN_BROKER_API_KEY", "")

    def wipe():
        creds_db.delete_credentials("dhan")
        totp_db.delete_secret("dhan")
        dhan_token_db.delete_token()

    wipe()
    yield
    wipe()


@pytest.fixture
def configured():
    creds_db.set_credentials("dhan", CLIENT, PIN)
    totp_db.set_secret("dhan", SECRET)


@pytest.fixture
def dhan(monkeypatch):
    """Fake auth endpoint: records params, replies from ``reply``."""

    class Fake:
        calls: list = []
        reply = (200, json.dumps({"accessToken": _jwt(24)}))

    fake = Fake()
    fake.calls = []

    def post(params):
        fake.calls.append(params)
        if isinstance(fake.reply, Exception):
            raise fake.reply
        return fake.reply

    monkeypatch.setattr(svc, "_post", post)
    return fake


def test_generate_sends_current_code_and_stores_encrypted(configured, dhan):
    token = svc.generate_token()
    assert dhan.calls[0]["dhanClientId"] == CLIENT
    assert dhan.calls[0]["pin"] == PIN
    assert pyotp.TOTP(SECRET).verify(dhan.calls[0]["totp"], valid_window=1)
    assert dhan_token_db.get_token() == token
    row = dhan_token_db.db_session.get(dhan_token_db.DhanDataToken, 1)
    assert token not in row.token_encrypted
    dhan_token_db.db_session.remove()


def test_request_is_post_with_query_params(monkeypatch):
    seen = {}

    class Conn:
        def __init__(self, host, timeout):
            seen["host"] = host

        def request(self, method, url, headers):
            seen.update(method=method, url=url)

        def getresponse(self):
            class R:
                status = 200

                def read(self):
                    return b"{}"

            return R()

        def close(self):
            seen["closed"] = True

    monkeypatch.setattr(svc.http.client, "HTTPSConnection", Conn)
    assert svc._post({"dhanClientId": "1", "pin": "2", "totp": "3"}) == (200, "{}")
    assert seen == {
        "host": "auth.dhan.co",
        "method": "POST",
        "url": "/app/generateAccessToken?dhanClientId=1&pin=2&totp=3",
        "closed": True,
    }


@pytest.mark.parametrize(
    "reply",
    [
        (200, json.dumps({"status": "error", "message": f"Invalid pin {PIN}"})),
        (401, json.dumps({"errorMessage": "Invalid TOTP"})),
        (502, "<html>bad gateway</html>"),
        OSError(f"cannot reach ?pin={PIN}"),
    ],
)
def test_failure_raises_once_without_leaking(configured, dhan, caplog, reply):
    dhan.reply = reply
    with caplog.at_level(logging.DEBUG), pytest.raises(dc.DhanAuthError) as err:
        svc.generate_token()
    assert len(dhan.calls) == 1  # never retried: wrong PINs can lock the account
    assert PIN not in str(err.value) and PIN not in caplog.text and SECRET not in caplog.text
    assert err.value.__context__ is None
    assert dhan_token_db.get_token() is None


def test_not_configured(dhan):
    with pytest.raises(dc.DhanAuthError, match="not set up"):
        svc.get_access_token()
    assert dhan.calls == []


def test_picks_longest_lived_valid_token(configured, dhan, monkeypatch):
    stored, env = _jwt(5), _jwt(9)
    dhan_token_db.save_token(stored)
    monkeypatch.setenv("DHAN_BROKER_API_KEY", env)
    assert svc.get_access_token() == env
    assert svc.get_access_token(rejected=env) == stored
    assert dhan.calls == []


def test_generates_when_all_expired_or_rejected(configured, dhan, monkeypatch):
    stored = _jwt(5)
    dhan_token_db.save_token(stored)
    monkeypatch.setenv("DHAN_BROKER_API_KEY", _jwt(0.05))  # 3 minutes left
    assert svc.get_access_token(rejected=stored) not in (stored, "")
    assert len(dhan.calls) == 1


# --- the client refreshing mid-run -------------------------------------------------


class _Resp:
    def __init__(self, status, body):
        self.status_code, self._body, self.text = status, body, json.dumps(body)

    def json(self):
        return self._body


class _HTTP:
    def __init__(self, *replies):
        self.replies, self.tokens = list(replies), []

    def post(self, url, json=None, headers=None):
        self.tokens.append(headers["access-token"])
        return _Resp(*self.replies.pop(0))


OK = (200, {"data": {"ce": None, "pe": None}})
REJECTED = (401, {"errorCode": "DH-901", "errorMessage": "expired"})


def _fetch(client):
    day = datetime(2026, 12, 17).date()
    return client.fetch_rolling(
        security_id="13",
        exchange_segment="NSE_FNO",
        instrument="OPTIDX",
        expiry_flag="WEEK",
        expiry_code=1,
        strike="ATM",
        option_type="CE",
        interval="1",
        from_date=day,
        to_date=day,
    )


def test_client_refreshes_before_expiry():
    old, new = _jwt(0.05), _jwt(24)
    http = _HTTP(OK)
    _fetch(
        dc.DhanOptionsClient(
            old, http=http, sleep=lambda s: None, token_provider=lambda rejected: new
        )
    )
    assert http.tokens == [new]


def test_client_swaps_rejected_token_and_retries():
    old, new = _jwt(5), _jwt(24)
    asked = []

    def provider(rejected):
        asked.append(rejected)
        return new

    http = _HTTP(REJECTED, OK)
    _fetch(dc.DhanOptionsClient(old, http=http, sleep=lambda s: None, token_provider=provider))
    assert http.tokens == [old, new] and asked == [old]


def test_client_stops_on_second_rejection():
    http = _HTTP(REJECTED, REJECTED)
    with pytest.raises(dc.DhanAuthError):
        _fetch(
            dc.DhanOptionsClient(
                _jwt(5), http=http, sleep=lambda s: None, token_provider=lambda rejected: _jwt(24)
            )
        )
    assert len(http.tokens) == 2


# --- API ---------------------------------------------------------------------------


@pytest.fixture
def api():
    from blueprints.dhan_data_token import dhan_data_token_bp

    app = Flask(__name__)
    app.config["TESTING"] = True
    app.secret_key = "test"  # pragma: allowlist secret
    app.register_blueprint(dhan_data_token_bp)
    tc = app.test_client()
    with tc.session_transaction() as sess:
        sess["user"] = "tester"
    return tc


FORM = {"client_id": CLIENT, "pin": PIN, "totp_secret": "jbsw y3dp ehpk 3pxp jbsw y3dp ehpk 3pxp"}


def test_api_save_generate_remove_never_echo(api, dhan):
    assert api.get("/api/dhan-token").get_json()["configured"] is False
    replies = [api.post("/api/dhan-token", json=FORM)]
    assert totp_db.get_secret("dhan") == SECRET
    replies.append(api.post("/api/dhan-token/generate"))
    body = replies[-1].get_json()
    assert body["configured"] and body["client_id"] == CLIENT and body["expires_at"]
    token = dhan_token_db.get_token()
    for r in replies:
        assert r.status_code == 200
        text = r.get_data(as_text=True)
        assert PIN not in text and SECRET not in text and token not in text
    body = api.delete("/api/dhan-token").get_json()
    assert body["configured"] is False and dhan_token_db.get_token() is None


def test_api_changing_login_drops_old_token(api):
    dhan_token_db.save_token(_jwt(5))
    api.post("/api/dhan-token", json=FORM)
    assert dhan_token_db.get_token() is None


@pytest.mark.parametrize(
    "bad", [{"client_id": "AB1234"}, {"pin": "12ab"}, {"pin": ""}, {"totp_secret": "123456"}]
)
def test_api_rejects_bad_input(api, bad):
    assert api.post("/api/dhan-token", json={**FORM, **bad}).status_code == 400
    assert svc.is_configured() is False


def test_api_generate_failure_is_502(api, configured, dhan):
    dhan.reply = (200, json.dumps({"message": "Invalid TOTP"}))
    r = api.post("/api/dhan-token/generate")
    assert r.status_code == 502 and "Invalid TOTP" in r.get_json()["message"]


def test_api_needs_login(api):
    with api.session_transaction() as sess:
        sess.clear()
    for call in (api.get, api.post, api.delete):
        assert call("/api/dhan-token").status_code == 401
    assert api.post("/api/dhan-token/generate").status_code == 401
