"""Tests for database/options_history_db.py (issue #794)."""

import json
import os
from datetime import date, datetime
from pathlib import Path

import pandas as pd
import pytest

from database import options_history_db as ohdb

REPO = Path(__file__).resolve().parents[1]
PROBE = REPO / "docs" / "research" / "data" / "2026-12-18_dhan_rollingoption_probe.json"

COORD = {
    "underlying": "NIFTY",
    "exchange_segment": "NSE_FNO",
    "instrument": "OPTIDX",
    "expiry_flag": "WEEK",
    "expiry_code": 1,
    "interval": "1",
}


@pytest.fixture(autouse=True)
def fresh_db(tmp_path, monkeypatch):
    monkeypatch.setenv("OPTIONS_HISTORY_DATABASE_PATH", str(tmp_path / "oh.duckdb"))
    ohdb._reset_for_tests()
    ohdb.init_database()
    yield
    ohdb._reset_for_tests()


def _side(ts, strike, vol=None, close=None):
    n = len(ts)
    return {
        "timestamp": ts,
        "open": close or [100.0] * n,
        "high": close or [100.0] * n,
        "low": close or [100.0] * n,
        "close": close or [100.0] * n,
        "volume": vol if vol is not None else [10] * n,
        "oi": [1000] * n,
        "iv": [15.0] * n,
        "spot": [25000.0] * n,
        "strike": strike,
    }


def test_conftest_redirect_never_points_at_repo_db():
    # The global conftest must redirect this path, or any test would open the
    # real db/options_history.duckdb.
    import test.conftest as cf

    redirected = cf._DB_ENV["OPTIONS_HISTORY_DATABASE_PATH"]
    assert redirected.startswith(cf._TMP_DB_DIR)
    live = os.path.normcase(str(REPO / "db" / "options_history.duckdb"))
    assert os.path.normcase(os.path.abspath(redirected)) != live


def test_epoch_to_ist():
    out = ohdb.epoch_to_ist([1796874300])
    assert out.iloc[0] == pd.Timestamp("2026-12-10 09:15:00")


def test_strike_offset_label():
    assert ohdb.strike_offset_label(0) == "ATM"
    assert ohdb.strike_offset_label(3) == "ATM+3"
    assert ohdb.strike_offset_label(-10) == "ATM-10"


@pytest.mark.skipif(not PROBE.exists(), reason="probe fixture missing")
def test_real_probe_payload_roundtrip():
    raw = json.loads(PROBE.read_text())
    df = ohdb.rolling_payload_to_frame(raw["one_day"], strike_offset=0, option_type="CE", **COORD)
    assert len(df) == 780
    assert df["ts"].iloc[0] == pd.Timestamp("2026-12-10 09:15:00")
    assert df["strike"].iloc[0] == 25950.0
    assert df["strike"].notna().all()
    assert df["ts"].iloc[-1] == pd.Timestamp("2026-12-11 15:44:00")
    assert ohdb.upsert_options_ohlcv(df) == 780
    assert ohdb.get_stats()["bars"] == 780


def test_none_side_and_empty_arrays_are_empty_frames():
    assert ohdb.rolling_payload_to_frame(
        {"data": {"ce": None, "pe": None}}, strike_offset=0, option_type="PE", **COORD
    ).empty
    empty = {k: [] for k in ("timestamp", "open", "close", "strike")}
    assert ohdb.rolling_payload_to_frame(
        {"data": {"ce": empty}}, strike_offset=4, option_type="CE", **COORD
    ).empty


def test_ragged_payload_raises():
    side = _side([1796874300, 1796874360], [25950.0, 25950.0])
    side["close"] = [1.0]
    with pytest.raises(ValueError, match="ragged"):
        ohdb.rolling_payload_to_frame(side, strike_offset=0, option_type="CE", **COORD)


def test_upsert_is_idempotent_and_updates():
    ts = [1796874300, 1796874360]
    df = ohdb.rolling_payload_to_frame(
        _side(ts, [25950.0] * 2, close=[100.0, 101.0]), strike_offset=0, option_type="CE", **COORD
    )
    ohdb.upsert_options_ohlcv(df)
    df2 = ohdb.rolling_payload_to_frame(
        _side(ts, [25950.0] * 2, close=[100.0, 105.0]), strike_offset=0, option_type="CE", **COORD
    )
    ohdb.upsert_options_ohlcv(df2)
    assert ohdb.get_stats()["bars"] == 2
    s = ohdb.get_contract_series(
        strike=25950.0,
        option_type="CE",
        **{k: COORD[k] for k in ("underlying", "expiry_flag", "expiry_code", "interval")},
    )
    assert list(s["close"]) == [100.0, 105.0]


def test_contract_series_pivots_across_offsets_and_flags_padding():
    # ATM flips between strikes minute to minute: the 25950 CE appears under
    # offset 0 at 09:15, offset -1 at 09:16 (spot moved up), offset 0 at 09:17.
    t = [1796874300, 1796874360, 1796874420]
    atm = _side(t, [25950.0, 26000.0, 25950.0], vol=[10, 10, 0])
    minus1 = _side(t, [25900.0, 25950.0, 25900.0], vol=[10, 7, 10])
    keys = {k: COORD[k] for k in ("underlying", "expiry_flag", "expiry_code", "interval")}
    ohdb.upsert_options_ohlcv(
        ohdb.rolling_payload_to_frame(atm, strike_offset=0, option_type="CE", **COORD)
    )
    ohdb.upsert_options_ohlcv(
        ohdb.rolling_payload_to_frame(minus1, strike_offset=-1, option_type="CE", **COORD)
    )
    s = ohdb.get_contract_series(strike=25950.0, option_type="CE", **keys)
    assert len(s) == 3
    assert list(s["strike_offset"]) == [0, -1, 0]
    assert list(s["traded"]) == [True, True, False]


def test_contract_series_missing_minute_is_absent_not_zero():
    keys = {k: COORD[k] for k in ("underlying", "expiry_flag", "expiry_code", "interval")}
    ohdb.upsert_options_ohlcv(
        ohdb.rolling_payload_to_frame(
            _side([1796874300, 1796874360], [25950.0, 26000.0]),
            strike_offset=0,
            option_type="CE",
            **COORD,
        )
    )
    s = ohdb.get_contract_series(strike=25950.0, option_type="CE", **keys)
    assert len(s) == 1  # 09:16 is a gap, not a zero row


def test_contract_series_overlap_prefers_offset_nearest_atm():
    t = [1796874300]
    keys = {k: COORD[k] for k in ("underlying", "expiry_flag", "expiry_code", "interval")}
    ohdb.upsert_options_ohlcv(
        ohdb.rolling_payload_to_frame(
            _side(t, [25950.0], close=[111.0]), strike_offset=2, option_type="CE", **COORD
        )
    )
    ohdb.upsert_options_ohlcv(
        ohdb.rolling_payload_to_frame(
            _side(t, [25950.0], close=[100.0]), strike_offset=0, option_type="CE", **COORD
        )
    )
    s = ohdb.get_contract_series(strike=25950.0, option_type="CE", **keys)
    assert list(s["close"]) == [100.0]


def test_fetch_log_resume_skips_ok_and_empty_retries_error():
    w1 = (date(2026, 12, 10), date(2026, 12, 11))
    w2 = (date(2026, 12, 12), date(2026, 12, 13))
    w3 = (date(2026, 12, 14), date(2026, 12, 15))
    base = {k: COORD[k] for k in ("underlying", "expiry_flag", "expiry_code", "interval")}
    ohdb.record_fetch(
        **base,
        strike_offset=0,
        option_type="CE",
        from_date=w1[0],
        to_date=w1[1],
        status="ok",
        rows=780,
    )
    ohdb.record_fetch(
        **base, strike_offset=0, option_type="CE", from_date=w2[0], to_date=w2[1], status="empty"
    )
    ohdb.record_fetch(
        **base,
        strike_offset=0,
        option_type="CE",
        from_date=w3[0],
        to_date=w3[1],
        status="error",
        error="DH-905",
    )
    pend = ohdb.pending_windows(
        **base, strike_offsets=[0], option_types=["CE", "PE"], windows=[w1, w2, w3]
    )
    got = {(p["option_type"], p["from_date"]) for p in pend}
    assert got == {("CE", w3[0]), ("PE", w1[0]), ("PE", w2[0]), ("PE", w3[0])}
    assert ohdb.get_stats()["fetch_log"] == {"ok": 1, "empty": 1, "error": 1}


def test_record_fetch_rejects_unknown_status():
    with pytest.raises(ValueError):
        ohdb.record_fetch(
            **{k: COORD[k] for k in ("underlying", "expiry_flag", "expiry_code", "interval")},
            strike_offset=0,
            option_type="CE",
            from_date=date(2026, 12, 10),
            to_date=date(2026, 12, 10),
            status="done",
        )


def test_underlyings_roundtrip():
    ohdb.upsert_underlyings(
        [
            {
                "symbol": "NIFTY",
                "exchange_segment": "NSE_FNO",
                "instrument": "OPTIDX",
                "security_id": 13,
            }
        ]
    )
    assert ohdb.get_underlying("NIFTY")["security_id"] == "13"
    assert ohdb.get_underlying("BANKNIFTY") is None


def test_init_is_idempotent():
    ohdb.init_database()
    ohdb.init_database()
    assert ohdb.get_stats()["bars"] == 0


def test_db_file_lands_in_redirected_path(tmp_path):
    assert ohdb.get_db_path() == str(tmp_path / "oh.duckdb")
    assert (tmp_path / "oh.duckdb").exists()
    assert datetime  # keep import used
