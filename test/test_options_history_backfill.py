"""Tests for the Dhan options client and backfill CLI (issue #796). No network."""

import base64
import json
from datetime import date, datetime, timedelta

import httpx
import pytest

from database import options_history_db as ohdb
from services import dhan_options_client as dc
from services import options_history_backfill as bf


def _jwt(exp: datetime, client_id="1100000000") -> str:
    def b64(d):
        return base64.urlsafe_b64encode(json.dumps(d).encode()).decode().rstrip("=")

    return f"{b64({'alg': 'HS512'})}.{b64({'dhanClientId': client_id, 'exp': int(exp.timestamp())})}.sig"


NOW = datetime(2026, 12, 18, 12, 0)
TOKEN = _jwt(NOW + timedelta(hours=10))


class _Resp:
    def __init__(self, status, body):
        self.status_code = status
        self._body = body
        self.text = json.dumps(body)

    def json(self):
        return self._body


class FakeHTTP:
    """Replies from a queue; records every request body."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.requests = []

    def post(self, url, json=None, headers=None):
        self.requests.append({"url": url, "json": json, "headers": headers})
        r = self.replies.pop(0) if self.replies else (200, {"data": {"ce": None, "pe": None}})
        if isinstance(r, Exception):
            raise r
        return _Resp(*r)


def _side(ts, strike=25950.0):
    n = len(ts)
    return {
        "timestamp": ts,
        "open": [1.0] * n,
        "high": [1.0] * n,
        "low": [1.0] * n,
        "close": [1.0] * n,
        "volume": [5] * n,
        "oi": [9] * n,
        "iv": [12.0] * n,
        "spot": [25900.0] * n,
        "strike": [strike] * n,
    }


def client(replies, **kw):
    sleeps = []
    c = dc.DhanOptionsClient(
        TOKEN,
        http=FakeHTTP(replies),
        sleep=sleeps.append,
        clock=lambda: 0.0,
        now=lambda: NOW,
        **kw,
    )
    c._sleeps = sleeps
    return c


ARGS = {
    "security_id": "13",
    "exchange_segment": "NSE_FNO",
    "instrument": "OPTIDX",
    "expiry_flag": "WEEK",
    "expiry_code": 1,
    "strike": "ATM",
    "option_type": "CE",
    "interval": "1",
    "from_date": date(2026, 12, 10),
    "to_date": date(2026, 12, 11),
}


@pytest.fixture(autouse=True)
def fresh_db(tmp_path, monkeypatch):
    monkeypatch.setenv("OPTIONS_HISTORY_DATABASE_PATH", str(tmp_path / "oh.duckdb"))
    ohdb._reset_for_tests()
    ohdb.init_database()
    yield
    ohdb._reset_for_tests()


# ---------------------------------------------------------------- client
def test_token_claims_and_repr_hide_token():
    c = client([])
    assert c.client_id == "1100000000"
    assert TOKEN not in repr(c)


def test_not_a_jwt_and_missing_token(monkeypatch):
    with pytest.raises(dc.DhanAuthError):
        dc.DhanOptionsClient("not-a-jwt")
    monkeypatch.delenv("DHAN_BROKER_API_KEY", raising=False)
    with pytest.raises(dc.DhanAuthError, match="not set"):
        dc.DhanOptionsClient()


def test_expired_token_is_refused_before_any_call():
    c = dc.DhanOptionsClient(_jwt(NOW - timedelta(minutes=1)), http=FakeHTTP([]), now=lambda: NOW)
    with pytest.raises(dc.DhanAuthError, match="expired"):
        c.check_token()


def test_request_shape_and_header():
    c = client([(200, {"data": {"ce": _side([1796874300]), "pe": None}})])
    body = c.fetch_rolling(**ARGS)
    req = c._http.requests[0]
    assert req["url"].endswith("/v2/charts/rollingoption")
    assert req["json"]["drvOptionType"] == "CALL" and req["json"]["strike"] == "ATM"
    assert req["json"]["fromDate"] == "2026-12-10" and req["json"]["toDate"] == "2026-12-11"
    assert req["headers"]["access-token"] == TOKEN
    assert "client-id" not in req["headers"]
    assert body["data"]["ce"]["timestamp"] == [1796874300]


def test_span_over_two_days_rejected_locally():
    c = client([])
    with pytest.raises(ValueError):
        c.fetch_rolling(**{**ARGS, "to_date": date(2026, 12, 12)})
    assert c._http.requests == []


@pytest.mark.parametrize(
    "reply,exc",
    [
        ((401, {"errorCode": "807", "errorMessage": "expired"}), dc.DhanAuthError),
        (
            (400, {"errorType": "x", "errorCode": "DH-901", "errorMessage": "bad token"}),
            dc.DhanAuthError,
        ),
        ((400, {"errorCode": "DH-902", "errorMessage": "no sub"}), dc.DhanSubscriptionError),
        (
            (400, {"status": "failed", "remarks": {"error_code": "806", "error_message": "x"}}),
            dc.DhanSubscriptionError,
        ),
        ((400, {"errorCode": "DH-905", "errorMessage": "bad values"}), dc.DhanRequestError),
    ],
)
def test_error_classification(reply, exc):
    c = client([reply])
    with pytest.raises(exc):
        c.fetch_rolling(**ARGS)
    assert len(c._http.requests) == 1  # never retried


def test_transient_retried_then_succeeds():
    c = client(
        [
            (429, {"errorCode": "805", "errorMessage": "too many"}),
            httpx.ConnectError("boom"),
            (502, {"errorMessage": "gateway"}),
            (200, {"data": {"ce": None, "pe": None}}),
        ]
    )
    assert c.fetch_rolling(**ARGS)["data"]["ce"] is None
    assert len(c._http.requests) == 4
    assert c._sleeps  # backed off


def test_transient_exhausted_raises():
    c = client([(503, {})] * 10)
    with pytest.raises(dc.DhanTransientError):
        c.fetch_rolling(**ARGS)
    assert len(c._http.requests) == dc.MAX_RETRIES + 1


def test_daily_cap():
    c = client([], daily_cap=5, calls_already_today=5)
    with pytest.raises(dc.DailyCapReached):
        c.fetch_rolling(**ARGS)
    assert c._http.requests == []


def test_rate_limiter_spacing():
    t = [0.0]
    sleeps = []

    def sleep(s):
        sleeps.append(s)
        t[0] += s

    lim = dc._RateLimiter(4.0, clock=lambda: t[0], sleep=sleep)
    for _ in range(5):
        lim.wait()
    assert t[0] == pytest.approx(1.0)  # 5 calls at 4/s → 4 gaps of 0.25s
    assert all(s == pytest.approx(0.25) for s in sleeps)


# ---------------------------------------------------------------- windows / master
def test_build_windows_pairs_consecutive_trading_days():
    weekday = lambda d: d.weekday() < 5  # noqa: E731
    w = bf.build_windows(date(2026, 12, 7), date(2026, 12, 13), weekday)
    assert w == [
        (date(2026, 12, 7), date(2026, 12, 8)),
        (date(2026, 12, 9), date(2026, 12, 10)),
        (date(2026, 12, 11), date(2026, 12, 11)),
    ]
    assert all((b - a).days <= 1 for a, b in w)


def test_build_windows_skips_holiday_and_respects_end():
    holiday = date(2026, 12, 8)
    td = lambda d: d.weekday() < 5 and d != holiday  # noqa: E731
    assert bf.build_windows(date(2026, 12, 7), date(2026, 12, 9), td) == [
        (date(2026, 12, 7), date(2026, 12, 7)),
        (date(2026, 12, 9), date(2026, 12, 9)),
    ]


MASTER = """SEM_EXM_EXCH_ID,SEM_SEGMENT,SEM_SMST_SECURITY_ID,SEM_INSTRUMENT_NAME,SEM_EXPIRY_CODE,SEM_TRADING_SYMBOL,SEM_LOT_UNITS,SEM_CUSTOM_SYMBOL,SEM_EXPIRY_DATE,SEM_STRIKE_PRICE,SEM_OPTION_TYPE,SEM_TICK_SIZE,SEM_EXPIRY_FLAG,SEM_EXCH_INSTRUMENT_TYPE,SEM_SERIES,SM_SYMBOL_NAME
NSE,I,13,INDEX,,NIFTY,1,,,,,,,,,NIFTY
BSE,I,51,INDEX,,SENSEX,1,,,,,,,,,SENSEX
NSE,E,2885,EQUITY,,RELIANCE,1,,,,,,,,EQ,RELIANCE
BSE,E,500325,EQUITY,,RELIANCE,1,,,,,,,,A,RELIANCE
NSE,D,99999,OPTSTK,,RELIANCE-Dec2026-1300-CE,500,,,,,,,,,
"""


def test_parse_scrip_master():
    rows = {
        r["symbol"]: r
        for r in bf.parse_scrip_master(MASTER, ["nifty", "SENSEX", "RELIANCE", "NOPE"])
    }
    assert rows["NIFTY"] == {
        "symbol": "NIFTY",
        "exchange_segment": "NSE_FNO",
        "instrument": "OPTIDX",
        "security_id": "13",
    }
    assert rows["SENSEX"]["exchange_segment"] == "BSE_FNO" and rows["SENSEX"]["security_id"] == "51"
    assert rows["RELIANCE"]["security_id"] == "2885" and rows["RELIANCE"]["instrument"] == "OPTSTK"
    assert "NOPE" not in rows


# ---------------------------------------------------------------- plan / execute
U = {
    "NIFTY": {
        "symbol": "NIFTY",
        "exchange_segment": "NSE_FNO",
        "instrument": "OPTIDX",
        "security_id": "13",
    }
}
WIN = [(date(2026, 12, 10), date(2026, 12, 11)), (date(2026, 12, 12), date(2026, 12, 12))]


def _plan(strikes=1, sides=("CE", "PE"), unders=U):
    return bf.plan(
        underlyings=unders,
        expiry_flag_for=lambda u: "WEEK",
        codes=[1],
        strikes=strikes,
        sides=list(sides),
        interval="1",
        windows=WIN,
    )


def test_plan_is_date_major_atm_first_and_clamps_stock_strikes():
    work = _plan(strikes=1)
    assert len(work) == 2 * 3 * 2
    assert work[0]["from_date"] == WIN[0][0] and work[0]["strike_offset"] == 0
    stock = {
        "RELIANCE": {
            "symbol": "RELIANCE",
            "exchange_segment": "NSE_FNO",
            "instrument": "OPTSTK",
            "security_id": "2885",
        }
    }
    offs = {w["strike_offset"] for w in _plan(strikes=10, sides=("CE",), unders=stock)}
    assert offs == set(range(-3, 4))


def test_execute_writes_ok_empty_and_resume_skips_them():
    work = _plan(strikes=0, sides=("CE",))
    replies = [
        (200, {"data": {"ce": _side([1796874300, 1796874360]), "pe": None}}),
        (200, {"data": {"ce": None, "pe": None}}),  # weekend-like empty
    ]
    s = bf.execute(work, client(replies), "1")
    assert (s.ok, s.empty, s.errors, s.bars, s.stopped) == (1, 1, 0, 2, None)
    assert ohdb.get_stats()["fetch_log"] == {"ok": 1, "empty": 1}
    assert _plan(strikes=0, sides=("CE",)) == []  # resume: nothing left


def test_execute_logs_request_error_and_continues_then_retries_on_resume():
    work = _plan(strikes=0, sides=("CE",))
    s = bf.execute(
        work,
        client(
            [(400, {"errorCode": "DH-905", "errorMessage": "bad"}), (200, {"data": {"ce": None}})]
        ),
        "1",
    )
    assert (s.errors, s.empty) == (1, 1)
    again = _plan(strikes=0, sides=("CE",))
    assert len(again) == 1 and again[0]["from_date"] == WIN[0][0]


def test_execute_stops_on_auth_error_without_logging_the_window():
    work = _plan(strikes=0)
    s = bf.execute(work, client([(401, {"errorCode": "807", "errorMessage": "expired"})]), "1")
    assert s.stopped and "token" in s.stopped
    assert ohdb.get_stats()["fetch_log"] == {}


def test_execute_stops_when_daily_cap_hit():
    work = _plan(strikes=1)
    s = bf.execute(work, client([], daily_cap=3), "1")
    assert s.stopped and "cap" in s.stopped
    assert s.ok + s.empty == 3


def test_execute_ragged_payload_is_error_not_stored():
    side = _side([1796874300, 1796874360])
    side["close"] = [1.0]
    s = bf.execute(
        _plan(strikes=0, sides=("CE",))[:1], client([(200, {"data": {"ce": side}})]), "1"
    )
    assert s.errors == 1 and ohdb.get_stats()["bars"] == 0


def test_cli_dry_run_makes_no_calls(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(
        bf, "ensure_underlyings", lambda syms, refresh=False: {s: U[s] for s in syms}
    )
    monkeypatch.setattr(bf, "_default_is_trading_day", lambda d: d.weekday() < 5)

    def boom(*a, **k):
        raise AssertionError("no client in dry run")

    monkeypatch.setattr(dc, "DhanOptionsClient", boom)
    rc = bf.main(
        [
            "--underlyings",
            "NIFTY",
            "--from",
            "2026-12-07",
            "--to",
            "2026-12-11",
            "--strikes",
            "2",
            "--dry-run",
            "--db",
            str(tmp_path / "oh.duckdb"),
        ]
    )
    assert rc == 0
    out = capsys.readouterr().out
    assert "windows=3" in out and "calls_to_make=30" in out  # 3 windows × 5 offsets × 2 sides


def test_app_does_not_import_options_history():
    from pathlib import Path

    src = (Path(__file__).resolve().parents[1] / "app.py").read_text(encoding="utf-8")
    assert "options_history" not in src and "dhan_options_client" not in src
