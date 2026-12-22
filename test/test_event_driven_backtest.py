"""R113 event-driven backtest (issue #825): no look-ahead, plan rules, gates."""

import json
from datetime import date, datetime, timedelta

import numpy as np
import pandas as pd
import pytest

from backtest.event_driven import forward_test as fwd
from backtest.event_driven import option_reprice as opt
from backtest.event_driven import score_events as se
from backtest.event_driven import simulate as sim
from backtest.event_driven.build_dataset import (
    filing_url,
    first_filings,
    period_end,
    sample_order,
    text_status,
)
from backtest.event_driven.common import Bars, entry_target, exit_target, runup_pct

SESSIONS = [date(2026, 1, d) for d in (5, 6, 7, 8, 9, 12, 13)]  # Mon-Fri, Mon-Tue


def session_bars(days, price=lambda day_i, minute: 100.0):
    ts, px = [], []
    for i, d in enumerate(days):
        start = datetime.combine(d, datetime.min.time()).replace(hour=9, minute=15)
        for m in range(375):
            ts.append(start + timedelta(minutes=m))
            px.append(price(i, m))
    return Bars(ts, np.array(px), np.array(px))


def frame(symbol, bars):
    return pd.DataFrame({"symbol": symbol, "ts": bars.ts, "open": bars.open, "close": bars.close})


@pytest.mark.parametrize(
    ("announced", "expected"),
    [
        ("2026-01-05 16:42:00", ("2026-01-06 09:30", "next_open")),
        ("2026-01-05 08:00:00", ("2026-01-05 09:30", "next_open")),
        ("2026-01-05 13:15:00", ("2026-01-05 13:20", "intraday")),
        ("2026-01-05 13:15:01", ("2026-01-05 13:21", "intraday")),
        ("2026-01-05 15:00:00", ("2026-01-06 09:30", "next_open")),
        ("2026-01-09 18:00:00", ("2026-01-12 09:30", "next_open")),
        ("2026-01-10 14:00:00", ("2026-01-12 09:30", "next_open")),
    ],
)
def test_entry_time(announced, expected):
    ts, mode = entry_target(datetime.fromisoformat(announced), SESSIONS)
    assert (ts, mode) == (datetime.fromisoformat(expected[0]), expected[1])


def test_entry_past_the_data_is_none():
    assert entry_target(datetime(2026, 1, 13, 16, 0), SESSIONS) is None


def test_exit_moves_to_1514_when_the_closing_auction_starts():
    days = [date(2026, 7, 31), date(2026, 8, 3), date(2026, 8, 4)]
    entry = datetime(2026, 7, 31, 9, 30)
    assert exit_target(entry, 1, days) == datetime(2026, 7, 31, 15, 15)
    assert exit_target(entry, 2, days) == datetime(2026, 8, 3, 15, 14)


def test_exit_is_1515_with_entry_session_as_day_one():
    entry = datetime(2026, 1, 8, 9, 30)
    assert exit_target(entry, 1, SESSIONS) == datetime(2026, 1, 8, 15, 15)
    assert exit_target(entry, 3, SESSIONS) == datetime(2026, 1, 12, 15, 15)
    assert exit_target(datetime(2026, 1, 13, 9, 30), 2, SESSIONS) is None


def test_reference_price_ignores_the_unfinished_bar():
    b = session_bars([SESSIONS[0]], lambda i, m: float(m))
    # At 10:00:30 the 10:00 bar is still open; the 09:59 bar (minute 44) is the last one known.
    assert b.last_close_before(datetime(2026, 1, 5, 10, 0, 30))[1] == 44.0
    assert b.last_close_before(datetime(2026, 1, 5, 9, 15, 30)) is None


def test_runup_never_reads_the_event_day_close_for_an_intraday_event():
    days = [date(2025, 12, 1) + timedelta(days=i) for i in range(25)]
    closes = [(d, 100.0) for d in days]
    event_day = days[-1]
    closes[-1] = (event_day, 999.0)
    got = runup_pct(
        closes, 110.0, datetime.combine(event_day, datetime.min.time()).replace(hour=13)
    )
    assert got == pytest.approx(10.0)


def test_runup_spans_twenty_sessions_before_and_after_the_close():
    days = [date(2025, 12, 1) + timedelta(days=i) for i in range(25)]
    closes = [(d, 100.0 + i) for i, d in enumerate(days)]
    at = datetime.combine(days[-1], datetime.min.time())
    # Intraday: 20th completed close back is index 4. Post-close: day 24 itself is
    # the last close, and 20 sessions before it is again index 4.
    for hour in (13, 17):
        assert runup_pct(closes, 104.0, at.replace(hour=hour)) == pytest.approx(0.0)
    assert runup_pct(closes[:10], 104.0, at) is None


def test_period_end_and_first_filing():
    text = "X Limited has submitted to the Exchange, the financial results for the period ended Jun 30, 2025."
    assert period_end(text) == "2025-06-30"
    assert period_end("no quarter here") is None
    df = pd.DataFrame(
        {
            "seq_id": ["late", "early"],
            "symbol": ["X", "X"],
            "announced_at": pd.to_datetime(["2025-07-20", "2025-07-10"]),
            "summary_text": [text, text],
        }
    )
    assert list(first_filings(df)["seq_id"]) == ["early"]


def test_filing_url_only_ever_points_at_the_known_host():
    good = "https://nsearchives.nseindia.com/corporate/a.pdf"
    assert filing_url(good) == good
    assert filing_url("https://nsearchives.nseindia.in/corporate/a.pdf") == good
    assert filing_url("https://nsearchives.nseindia.in.evil.test/a.pdf") is None
    assert filing_url("https://nsearchives.nseindia.com/a.zip") is None
    assert filing_url(None) is None


def test_filing_with_scanned_tables_is_not_usable():
    letter = "The board approved the results for the quarter. " * 100
    assert text_status("short") == "scanned_or_empty"
    assert text_status(letter) == "tables_unreadable"
    assert text_status(letter + "Profit 1,234 56.78 " * 50) == "ok"


def test_sample_order_is_seeded_and_balanced():
    ev = pd.DataFrame({"seq_id": [str(i) for i in range(40)], "period_end": ["a", "b"] * 20})
    order = sample_order(ev)
    assert order == sample_order(ev) and sorted(order) == sorted(ev["seq_id"])
    assert sum(int(i) % 2 for i in order[:10]) == 5


def priced_one(stock, nifty=None, announced="2026-01-05 16:00:00", ref=100.0):
    bars = pd.concat([frame("X", stock), frame("NIFTY", nifty or session_bars(SESSIONS))])
    ev = pd.DataFrame(
        {
            "seq_id": ["1"],
            "symbol": ["X"],
            "period_end": ["2025-12-31"],
            "announced_at": pd.to_datetime([announced]),
            "ref_price": [ref],
        }
    )
    return sim.price_events(ev, bars)


def signal(side, prob=0.7):
    return pd.DataFrame({"seq_id": ["1"], "side": [side], "prob": [prob]})


def test_day_three_return_and_abnormal_return():
    # Entry day is session 1 (Jan 6); day 3 is session 3 (Jan 8).
    stock = session_bars(SESSIONS, lambda i, m: 110.0 if i >= 3 else 100.0)
    nifty = session_bars(SESSIONS, lambda i, m: 102.0 if i >= 3 else 100.0)
    p = priced_one(stock, nifty)
    assert p.loc[0, "problem"] is None
    assert p.loc[0, ["ret_1", "ret_2", "ret_3"]].tolist() == pytest.approx([0, 0, 10])
    t = sim.make_trades(p, signal(-1))
    assert t["gross_pct"].iloc[0] == pytest.approx(-10)
    assert t["abnormal_pct"].iloc[0] == pytest.approx(-8)


@pytest.mark.parametrize(
    ("ref", "side", "traded"),
    [
        (100 / 1.046, 1, False),
        (100 / 1.044, 1, True),
        (100 / 1.046, -1, True),
        (100 / 0.95, -1, False),
    ],
)
def test_gap_filter_blocks_only_moves_in_the_trade_direction(ref, side, traded):
    p = priced_one(session_bars(SESSIONS), ref=ref)
    assert len(sim.make_trades(p, signal(side))) == int(traded)


def test_no_trade_signal_places_nothing():
    assert sim.make_trades(priced_one(session_bars(SESSIONS)), signal(0)).empty


def test_muhurat_session_is_not_a_trading_day():
    n = session_bars(SESSIONS)
    keep = [
        i for i, t in enumerate(n.ts) if t.date() != SESSIONS[2] or 13 * 60 <= t.hour * 60 < 14 * 60
    ]
    short = Bars([n.ts[i] for i in keep], n.open[keep], n.close[keep])
    assert SESSIONS[2] in {t.date() for t in short.ts}
    assert sim.full_sessions(short) == [d for d in SESSIONS if d != SESSIONS[2]]


def test_demerger_gap_is_excluded_not_booked_as_a_loss():
    p = priced_one(session_bars(SESSIONS, lambda i, m: 67.0 if i >= 2 else 100.0))
    assert p.loc[0, "problem"] == "corporate_action"
    assert sim.make_trades(p, signal(1)).empty


def test_charges():
    # CNC on Rs1L: 200 STT + 5.94 exchange + 0.2 SEBI + 15 stamp + 1.11 GST + 15.34 DP.
    assert sim.charges_pct(1) == pytest.approx(0.2376, abs=1e-3)
    # Futures: 50 STT + 3.66 + 0.2 + 2 stamp + 40 brokerage + 7.89 GST.
    assert sim.charges_pct(-1) == pytest.approx(0.1038, abs=1e-3)


def trades(net, prob):
    """Trades whose NET return at the gate slippage is exactly ``net``."""
    n = len(net)
    return pd.DataFrame(
        {
            "gross_pct": np.array(net) + 2 * sim.GATE_SLIPPAGE,
            "abnormal_pct": 0.0,
            "charges_pct": 0.0,
            "prob": prob,
            "exit_ts": pd.date_range("2026-01-01", periods=n),
        }
    )


def passed(t):
    return [ok for ok, _ in sim.gates(t).values()]


def test_gates_all_pass_for_a_good_calibrated_scorer():
    assert passed(trades([2.0] * 80 + [-1.0] * 20, 0.8)) == [True] * 5


def test_each_gate_can_fail():
    assert passed(trades([2.0] * 63 + [-1.0] * 16, 0.8))[0] is False  # 79 trades
    assert passed(trades([2.0] * 50 + [-1.0] * 50, 0.9))[1:3] == [False, False]  # overconfident
    assert passed(trades([1.0] * 58 + [-1.0] * 42, 0.6))[3] is False  # PF 1.38
    assert passed(trades([-1.5] * 90 + [200.0] * 10, 0.6))[4] is False  # 13.5% drawdown first


def test_unmeasurable_gates_do_not_pass():
    assert passed(trades([2.0] * 80 + [-1.0] * 20, 0.6))[2] is False  # empty 70% bucket
    assert passed(trades([2.0] * 80 + [-1.0] * 20, np.nan))[1] is False  # no probabilities
    assert passed(sim.make_trades(priced_one(session_bars(SESSIONS)), signal(0))) == [False]


# --- scorer -----------------------------------------------------------------


def test_replay_refuses_a_model_that_may_know_the_outcome():
    first = date(2025, 7, 10)
    se.check_blind(se.MODEL, first, None)
    with pytest.raises(SystemExit, match="not a blind replay"):
        se.check_blind("gpt-5.6-terra", first, None)
    se.check_blind("gpt-5.6-terra", date(2026, 7, 7), None)
    with pytest.raises(SystemExit, match="Unknown training cutoff"):
        se.check_blind("some-new-model", first, None)
    with pytest.raises(SystemExit, match="not a blind replay"):
        se.check_blind("some-new-model", first, date(2025, 8, 31))


def test_prompt_holds_no_post_event_field():
    event = {
        "seq_id": "7",
        "symbol": "X",
        "company_name": "X Ltd",
        "industry": "IT",
        "announced_at": pd.Timestamp("2026-01-05 16:00"),
        "period_end": "2025-12-31",
        "ref_price": 100.0,
        "runup_stock_pct": 1.0,
        "runup_nifty_pct": 0.5,
        "ret_3": 98765.4,
        "move_to_entry_pct": 98765.4,
    }
    prompt = se.build_prompt(event, "filing body")
    assert "98765" not in prompt and "filing body" in prompt


ANSWER = {
    "event_id": "7",
    "surprise_score": 3,
    "priced_in_risk": "LOW",
    "direction": "LONG",
    "confidence_pct": 74,
    "expected_holding_days": 3,
    "key_catalyst_driver": "x",
    "invalidation_trigger": "y",
}


class FakeResponse:
    def __init__(self, status, body):
        self.status_code, self._body, self.text = status, body, json.dumps(body)

    def json(self):
        return self._body


class FakeClient:
    def __init__(self, *responses):
        self.responses, self.calls = list(responses), []

    def post(self, url, json):
        self.calls.append(json)
        return self.responses.pop(0)


def completed(answer):
    content = [{"type": "output_text", "text": json.dumps(answer)}]
    return FakeResponse(
        200,
        {
            "status": "completed",
            "output": [{"type": "reasoning"}, {"type": "message", "content": content}],
            "usage": {"input_tokens": 10},
        },
    )


def test_call_parses_the_answer_and_sends_a_strict_schema(monkeypatch):
    monkeypatch.setattr(se.time, "sleep", lambda s: None)
    client = FakeClient(FakeResponse(429, {}), completed(ANSWER))
    answer, usage = se.call(client, "gpt-5", "medium", "7", "p")
    assert answer == ANSWER and usage == {"input_tokens": 10}
    assert client.calls[0]["text"]["format"]["strict"] is True
    assert client.calls[0]["store"] is False


def test_no_credits_stops_at_once_instead_of_retrying():
    body = {"error": {"message": "You have no credits remaining.", "code": "x"}}
    client = FakeClient(FakeResponse(429, body))
    with pytest.raises(se.Fatal, match="no credits"):
        se.call(client, se.MODEL, "medium", "7", "p")
    assert len(client.calls) == 1


def test_bad_key_stops_the_run_and_bad_answers_are_rejected():
    bad_key = FakeResponse(401, {"error": {"code": "invalid_api_key"}})
    with pytest.raises(se.Fatal, match="401 invalid_api_key"):
        se.call(FakeClient(bad_key), "gpt-5", "medium", "7", "p")
    for change in ({"event_id": "8"}, {"confidence_pct": 140}):
        with pytest.raises(ValueError):
            se.call(FakeClient(completed(ANSWER | change)), "gpt-5", "medium", "7", "p")
    with pytest.raises(ValueError, match="incomplete"):
        se.call(
            FakeClient(FakeResponse(200, {"status": "incomplete"})), "gpt-5", "medium", "7", "p"
        )


def test_key_comes_from_env_file_first(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "from-environment")  # pragma: allowlist secret
    assert se.read_key(tmp_path) == "from-environment"
    (tmp_path / ".env").write_text("OPEN_API_KEY = 'from-file'\n")  # pragma: allowlist secret
    assert se.read_key(tmp_path) == "from-file"
    (tmp_path / ".env").unlink()
    monkeypatch.delenv("OPENAI_API_KEY")
    with pytest.raises(SystemExit, match="No key"):
        se.read_key(tmp_path)


def forward_trades(gross):
    ts = pd.date_range("2027-01-15 15:14", periods=len(gross), freq="D")
    return pd.DataFrame({"gross_pct": gross, "charges_pct": 0.0, "exit_ts": ts})


def test_forward_test_can_stop_but_not_pass_on_few_trades():
    assert fwd.decide(pd.DataFrame())[0] == "CONTINUE"
    assert fwd.decide(forward_trades([0.5] * 79))[0] == "STOP"  # exactly zero after slippage
    assert fwd.decide(forward_trades([3.0] * 79))[0] == "CONTINUE"


def test_forward_test_passes_only_when_every_condition_holds():
    good = [2.5, 2.5, -0.5] * 30
    assert fwd.decide(forward_trades(good))[0] == "PASS (paper trading only)"
    assert fwd.decide(forward_trades([1.5, -0.5] * 45))[0] == "STOP"  # profit factor 1.0
    lucky = [0.45] * 87 + [40.0] * 3
    assert sim.profit_factor(np.array(lucky) - 0.5) > 1.45
    assert fwd.decide(forward_trades(lucky))[0] == "STOP"  # three trades make all of it


def test_forward_quarter_keeps_only_the_rules_trades(tmp_path):
    row = {"problem": None, "move_to_entry_pct": 0.0, "ret_3": 2.0, "nifty_3": 0.0}
    row["exit_ts_3"] = datetime(2027, 1, 20, 15, 14)
    ids = ["yes", "unsure", "flat", "old_quarter"]
    quarters = ["2026-12-31"] * 3 + ["2026-09-30"]
    pd.DataFrame(
        [{**row, "seq_id": i, "period_end": q} for i, q in zip(ids, quarters, strict=True)]
    ).to_parquet(tmp_path / "priced.parquet")
    answers = [("LONG", 65), ("LONG", 64), ("NO_TRADE", 90), ("LONG", 80)]
    lines = [
        json.dumps({"event_id": i, "direction": d, "confidence_pct": c})
        for i, (d, c) in zip(ids, answers, strict=True)
    ]
    (tmp_path / f"scores_{fwd.MODEL}_{fwd.EFFORT}.jsonl").write_text("\n".join(lines))
    assert fwd.quarter_trades(tmp_path, "2026-12-31")["seq_id"].tolist() == ["yes"]


def test_forward_quarter_end():
    assert fwd.is_quarter_end(date(2026, 12, 31)) and fwd.is_quarter_end(date(2027, 6, 30))
    assert not fwd.is_quarter_end(date(2027, 1, 31)) and not fwd.is_quarter_end(date(2027, 3, 30))


def test_option_contract_outlives_the_trade():
    assert opt.monthly_expiry(2025, 7) == date(2025, 7, 31)  # Thursday
    assert opt.monthly_expiry(2027, 1) == date(2027, 1, 26)  # Tuesday
    assert opt.pick_expiry(date(2027, 1, 15), date(2027, 1, 19)) == (1, date(2027, 1, 26))
    # Near month too close: next month, which becomes the near month after expiry.
    assert opt.pick_expiry(date(2027, 1, 25), date(2027, 1, 28)) == (2, date(2027, 2, 23))
    assert opt.exit_code(date(2027, 1, 25), date(2027, 1, 28)) == 1
    assert opt.exit_code(date(2027, 1, 21), date(2027, 1, 25)) == 2


def test_option_exit_uses_the_same_strike_or_says_it_is_an_estimate():
    at = datetime(2027, 1, 19, 15, 14)
    epoch = (at - datetime(1970, 1, 1)).total_seconds() - 19800
    bar = {"timestamp": [epoch], "volume": [10], "spot": [130.0], "open": [1.0]}
    same = {"CE_exit_0": {**bar, "strike": [100.0], "close": [31.0]}}
    assert opt.exit_price(same, "CE", 100.0, 5.0, at) == (31.0, False)
    moved = {"CE_exit_0": {**bar, "strike": [130.0], "close": [3.0]}}
    assert opt.exit_price(moved, "CE", 100.0, 5.0, at) == (30.0, True)
    assert opt.exit_price(moved, "CE", 100.0, 5.0, at + timedelta(hours=2)) is None
