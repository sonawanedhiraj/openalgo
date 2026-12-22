"""results_gap: the two rules, contract choice, entries, exits and restarts for all
three vehicles, with fakes at every outside seam; then one round trip per vehicle
through the REAL sandbox order book (issue #841)."""

from datetime import date, datetime, time, timedelta, timezone

import pytest

import database.results_gap_db as db
import restx_api  # noqa: F401  (imported first, as app.py does)
import services.results_gap_service as rg

IST = timezone(timedelta(hours=5, minutes=30))
D1 = date(2026, 11, 2)  # a Monday
D2, D3, D4 = D1 + timedelta(days=1), D1 + timedelta(days=2), D1 + timedelta(days=3)
FILED = datetime(2026, 11, 1, 18, 0)  # Sunday evening


def next_day(d: date) -> date:
    d += timedelta(days=1)
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d


@pytest.fixture(autouse=True)
def _tables():
    db.init_db()
    for m in (db.ResultsGapTrade, db.ResultsGapFiling, db.ResultsGapDay, db.ResultsGapConfig):
        db.db_session.query(m).delete()
    db.db_session.commit()
    db.db_session.remove()


class World:
    """Fake NSE feed, prices, contracts and broker."""

    def __init__(self, **config):
        self.at = datetime.combine(D1, time(9, 20), IST)
        self.filings: list[dict] = []
        self.px: dict[str, float] = {}
        self.oi = 1_000_000
        self.orders: list[dict] = []
        self.answers: dict[str, dict | None] = {}
        self.book: dict[str, int] | None = {}
        self.refuse: str | None = None
        self.hold_fills = False
        self.mode = "sandbox"
        self.sent: list[str] = []
        self.closes = [100.0 + i for i in range(30)]  # NIFTY rising
        self.cfg = rg.resolve_config(config)
        self.svc = self.service()

    def service(self) -> rg.ResultsGapService:
        svc = rg.ResultsGapService(
            rg.Seams(
                feed=lambda a, b: self.filings,
                fno_stocks=lambda: {f["symbol"] for f in self.filings} | {"X"},
                bars_1m=self.bars,
                nifty_closes=lambda d: self.closes,
                quotes=self.quotes,
                contracts=self.contracts,
                place=self.place,
                fill=self.answers.get,
                book_qty=lambda s, e, p: None if self.book is None else self.book.get(s, 0),
                mode=lambda: self.mode,
                notify=self.sent.append,
                is_trading_day=lambda d: d.weekday() < 5,
                next_trading_day=next_day,
                config=lambda: self.cfg,
                now=lambda: self.at,
                sleep=lambda s: None,
            )
        )
        svc.paused = lambda: False
        return svc

    def file(self, symbol: str, at: datetime = FILED, quarter: str = "2026-09-30") -> None:
        n = str(len(self.filings) + 1)
        self.filings.append(
            {
                "seq_id": n,
                "symbol": symbol,
                "period_end": quarter,
                "announced_at": at,
                "url": None,
            }
        )

    def bars(self, symbol, _exch, start, end):
        if start == end:  # today's 09:30 price
            p = self.px[symbol]
            return [(datetime.combine(start, time(9, 30)), p, p)]
        p = self.closes[-1] if symbol == "NIFTY" else 100.0
        return [(datetime(2026, 10, 30, 15, 29), p, p)]

    def quotes(self, keys):
        out = {}
        for sym, exch in keys:
            if sym in self.px:
                out[(sym, exch)] = {
                    "ltp": self.px[sym],
                    "bid": None,
                    "ask": None,
                    "oi": self.oi,
                }
        return out

    def contracts(self, stock, kind):
        strikes = [0.0] if kind == "FUT" else [80.0, 85.0, 90.0, 95.0, 100.0, 105.0, 110.0]
        out = []
        for exp in ("05-NOV-26", "24-NOV-26"):
            for k in strikes:
                name = f"{stock}{exp.replace('-', '')}{k:g}{kind}"
                self.px.setdefault(name, 10.0 if strikes[0] else self.px[stock])
                out.append({"symbol": name, "strike": k, "expiry": exp, "lotsize": 50})
        return out

    def place(self, order):
        if self.refuse:
            return {"status": "error", "message": self.refuse}
        self.orders.append(order)
        oid = str(len(self.orders))
        signed = order["quantity"] * (1 if order["action"] == "BUY" else -1)
        if not self.hold_fills:
            if self.book is not None:
                self.book[order["symbol"]] = self.book.get(order["symbol"], 0) + signed
            self.answers[oid] = {
                "status": "filled",
                "price": self.px[order["symbol"]],
                "qty": order["quantity"],
            }
        return {"status": "success", "orderid": oid}

    def tick(self, day: date, hhmm: str, **prices) -> None:
        self.px.update(prices)
        self.at = datetime.combine(day, time.fromisoformat(hhmm), IST).replace(second=2)
        self.svc.tick()

    def rows(self) -> dict[str, dict]:
        return {r.symbol: db.trade_to_dict(r) for r in db.recent_trades()}


def short(w: World) -> dict:
    """One rule A signal: X down 6% at 09:30."""
    w.file("X")
    w.svc.arm()
    w.tick(D1, "09:30", X=94.0)
    return w.rows()["X"]


# ---- pure rules -----------------------------------------------------------
@pytest.mark.parametrize(
    ("at", "want"),
    [
        (datetime(2026, 11, 2, 8, 30), D1),  # before the open
        (datetime(2026, 11, 2, 12, 0), None),  # market hours
        (datetime(2026, 11, 2, 15, 0), D2),
        (datetime(2026, 11, 6, 20, 0), date(2026, 11, 9)),  # Friday evening
        (datetime(2026, 11, 7, 12, 0), date(2026, 11, 9)),  # Saturday
    ],
)
def test_entry_session(at, want):
    assert rg.entry_session(at, lambda d: d.weekday() < 5, next_day) == want


def test_rules():
    assert rg.rule_a(-5.0, 5.0) == "SHORT"
    assert rg.rule_a(-4.9, 5.0) is None
    assert rg.rule_a(9.0, 5.0) is None
    assert rg.rule_b(3.0, 1.0, 103.0, 103.5, 3.0) == "LONG"
    assert rg.rule_b(-3.0, 1.0, 97.0, 96.5, 3.0) == "SHORT"
    assert rg.rule_b(3.0, 1.0, 103.0, 102.5, 3.0) is None  # gave back since 09:30
    assert rg.rule_b(3.0, 0.0, 103.0, 103.5, 3.0) is None  # NIFTY not rising
    assert rg.rule_b(3.0, None, 103.0, 103.5, 3.0) is None
    assert rg.rule_b(2.9, 1.0, 102.9, 103.5, 3.0) is None


def test_pick_contract():
    w = World()
    w.px["X"] = 100.0
    # 5 Nov expiry is only one day after a 4 Nov exit, so the next one is used
    fut = rg.pick_contract(w.contracts("X", "FUT"), D3, 100.0, "SHORT", None)
    assert fut["expiry"] == "24-NOV-26"
    call = rg.pick_contract(w.contracts("X", "CE"), D3, 101.0, "LONG", 2)
    put = rg.pick_contract(w.contracts("X", "PE"), D3, 101.0, "SHORT", 2)
    assert (call["strike"], put["strike"]) == (90.0, 110.0)
    assert rg.pick_contract(w.contracts("X", "CE"), D3, 80.0, "LONG", 2) is None
    assert rg.pick_contract(w.contracts("X", "FUT"), date(2026, 11, 23), 1, "LONG", None) is None


def test_validate_config():
    ok, bad = rg.validate_config({"vehicle": "options", "max_open": 2, "stop_pct": None})
    assert ok == {"vehicle": "options", "max_open": 2, "stop_pct": None} and not bad
    for body in ({"vehicle": "margin"}, {"max_open": 0}, {"lots": 1.5}, {"stop_pct": "x"}):
        values, errors = rg.validate_config(body)
        assert errors and not values
    assert rg.validate_config({"stop_pct": float("nan")})[1]


# ---- entries --------------------------------------------------------------
def test_futures_short_enters_and_exits_on_day_three():
    w = World()
    r = short(w)
    assert (r["status"], r["side"], r["action"]) == ("open", "SHORT", "SELL")
    assert w.orders[0]["exchange"] == "NFO" and w.orders[0]["product"] == "NRML"
    assert r["exit_date"] == D3.isoformat() and r["quantity"] == 50
    w.tick(D2, "15:14", X=93.0)
    w.tick(D3, "15:13", X=90.0)
    assert len(w.orders) == 1
    w.px[r["instrument"]] = 90.0
    w.tick(D3, "15:14")
    r = w.rows()["X"]
    assert (r["status"], r["exit_reason"], w.orders[1]["action"]) == ("closed", "day3", "BUY")
    assert r["gross_pnl"] == 200.0 and r["net_pnl"] == pytest.approx(200.0 - r["charges_inr"])


def test_cash_never_shorts_but_buys_a_long():
    w = World(vehicle="cash")
    r = short(w)
    assert (r["status"], r["reason"], w.orders) == ("skipped", "cash_cannot_short", [])
    w = World(vehicle="cash")
    w.file("UP")
    w.filings[0]["seq_id"] = "9"
    w.svc.arm = lambda: None
    db.db_session.query(db.ResultsGapDay).delete()
    db.db_session.commit()
    w.svc = w.service()
    w.at = datetime.combine(D1, time(9, 20), IST)
    w.svc.arm()
    w.tick(D1, "09:30", UP=104.0)
    w.tick(D1, "10:30", UP=105.0)
    r = w.rows()["UP"]
    assert (r["rule"], r["side"], r["quantity"]) == ("B", "LONG", 952)
    assert w.orders == [
        {"symbol": "UP", "exchange": "NSE", "product": "CNC", "action": "BUY", "quantity": 952}
    ]


def test_options_buy_a_put_for_a_short():
    w = World(vehicle="options")
    r = short(w)
    assert (r["action"], r["strike"]) == ("BUY", 110.0)  # nearest 95, three strikes in
    assert r["instrument"].endswith("PE") and r["entry_oi_lots"] == 20000


@pytest.mark.parametrize("oi", [499 * 50, None])
def test_options_skip_thin_or_unknown_open_interest(oi):
    w = World(vehicle="options")
    w.oi = oi
    assert short(w)["reason"] == "low_open_interest" and not w.orders


def test_max_open_takes_the_biggest_gaps():
    w = World(max_open=2)
    for s in ("P", "Q", "R"):
        w.file(s)
    w.svc.arm()
    w.tick(D1, "09:30", P=94.0, Q=90.0, R=92.0)
    got = {s: r["status"] for s, r in w.rows().items()}
    assert got == {"Q": "open", "R": "open", "P": "skipped"}


def test_rule_b_follows_a_short_and_never_reuses_a_rule_a_filing():
    w = World()
    w.file("X")
    w.file("Y")
    w.svc.arm()
    w.tick(D1, "09:30", X=94.0, Y=96.0)
    w.tick(D1, "10:30", X=93.0, Y=95.5)
    assert {(r["symbol"], r["rule"]) for r in w.rows().values()} == {("X", "A"), ("Y", "B")}
    assert len(w.orders) == 2


def test_refiled_split_and_market_hours_filings_are_ignored():
    w = World()
    w.file("X", datetime(2026, 10, 30, 12, 0))  # first filing, in market hours
    w.file("X")  # the same quarter again
    w.file("SPLIT")
    w.svc.arm()
    w.tick(D1, "09:30", X=90.0, SPLIT=50.0)
    assert not w.rows()
    notes = {(f.symbol, f.seq_id): f.note for f in db.filings()}
    assert notes == {
        ("X", "1"): "filed_in_market_hours",
        ("X", "2"): "refiled",
        ("SPLIT", "3"): "gap_over_20pct",
    }


def test_missed_rule_is_not_entered_late():
    w = World()
    w.file("X")
    w.svc.arm()
    w.tick(D1, "09:36", X=94.0)
    assert not w.rows() and any("rule A was missed" in m for m in w.sent)


def test_refused_entry_is_paper_and_never_pnl():
    w = World()
    w.refuse = "margin"
    r = short(w)
    assert (r["status"], r["fill"], r["net_pnl"]) == ("rejected", "paper", None)
    assert not db.held_trades() and not db.real_closed_rows()


def test_entry_rejected_after_the_ack():
    w = World()
    w.hold_fills = True
    r = short(w)
    assert r["status"] == "placed"
    w.answers["1"] = {"status": "rejected", "price": None, "qty": 0, "message": "RMS"}
    w.tick(D1, "09:31")
    assert w.rows()["X"]["fill"] == "paper" and len(w.orders) == 1


# ---- exits ----------------------------------------------------------------
def test_emergency_stop_and_day_one_cut():
    w = World()
    short(w)
    w.tick(D1, "11:00", X=94 * 1.069)
    assert w.rows()["X"]["status"] == "open"
    w.tick(D1, "11:01", X=94 * 1.071)
    assert w.rows()["X"]["exit_reason"] == "stop"

    w = World()
    w.file("Z")
    w.filings[0]["seq_id"] = "77"
    db.db_session.query(db.ResultsGapDay).delete()
    db.db_session.commit()
    w.svc.arm()
    w.tick(D1, "09:30", Z=94.0)
    w.tick(D1, "15:10", Z=96.0)
    assert w.rows()["Z"]["status"] == "open"
    w.tick(D1, "15:11", Z=96.0)
    assert w.rows()["Z"]["exit_reason"] == "day1_cut"


def test_day_one_cut_does_not_apply_on_day_two():
    w = World()
    short(w)
    w.tick(D2, "15:11", X=97.0)
    assert w.rows()["X"]["status"] == "open"


def test_restart_repeats_nothing_and_still_exits():
    w = World()
    short(w)
    w.svc = w.service()
    w.tick(D1, "09:31")
    w.svc = w.service()
    w.tick(D1, "09:32")
    assert len(w.orders) == 1
    w.svc = w.service()
    w.tick(D3, "15:14")
    assert w.rows()["X"]["status"] == "closed" and len(w.orders) == 2


def test_app_off_on_exit_day_exits_next_morning():
    w = World()
    short(w)
    w.tick(D4, "09:16")
    assert w.rows()["X"]["exit_reason"] == "late" and w.rows()["X"]["status"] == "closed"


def test_flat_book_sends_no_exit_and_unreadable_book_does():
    w = World()
    short(w)
    w.book.clear()
    w.tick(D3, "15:14")
    assert w.rows()["X"]["status"] == "error" and len(w.orders) == 1

    w = World()
    w.filings = []
    db.db_session.query(db.ResultsGapTrade).delete()
    db.db_session.query(db.ResultsGapDay).delete()
    db.db_session.commit()
    short(w)
    w.book = None
    w.tick(D3, "15:14")
    assert w.rows()["X"]["status"] == "closed"


def test_refused_exit_is_retried_and_alerted():
    w = World()
    short(w)
    w.refuse = "no margin"
    w.tick(D3, "15:14")
    assert w.rows()["X"]["status"] == "open" and any("EXIT" in m for m in w.sent)
    w.refuse = None
    w.tick(D3, "15:15")
    assert len(w.orders) == 1  # waits five minutes between attempts
    w.tick(D3, "15:19")
    r = w.rows()["X"]
    assert (r["status"], r["exit_reason"]) == ("closed", "day3")


def test_exit_waits_when_the_mode_was_switched():
    w = World()
    short(w)
    w.mode = "live"
    w.tick(D3, "15:14")
    assert len(w.orders) == 1 and any("Switch it back" in m for m in w.sent)


def test_vehicle_change_leaves_open_trades_alone():
    w = World()
    instrument = short(w)["instrument"]
    w.cfg = rg.resolve_config({"vehicle": "cash"})
    w.tick(D3, "15:14")
    assert w.orders[1]["symbol"] == instrument and w.rows()["X"]["status"] == "closed"


def test_summary_counts():
    w = World()
    short(w)
    w.at = datetime.combine(D1, time(15, 45), IST)
    s = w.svc.run_eod_summary()
    assert (s["filings"], s["entered"], s["closed"], s["open"]) == (1, 1, 0, 1)


def test_jobs_register():
    from apscheduler.schedulers.background import BackgroundScheduler

    sched = BackgroundScheduler()
    World().svc.register_jobs(sched)
    assert {j.id for j in sched.get_jobs()} == {
        "results_gap_arm",
        "results_gap_tick",
        "results_gap_eod_summary",
    }


# ---- the real sandbox book ------------------------------------------------
# The sandbox settles expired contracts by the real clock, so this one is in the future.
EXPIRY = f"{date.today() + timedelta(days=60):%d-%b-%y}".upper()
CODE = EXPIRY.replace("-", "")


@pytest.fixture
def sandbox(monkeypatch):
    from database.auth_db import upsert_api_key
    from database.symbol import SymToken
    from database.symbol import db_session as sym_session

    key = "k" * 64
    upsert_api_key("results-gap-test", key)
    monkeypatch.setattr("services.redbar_put_service._api_key", lambda: key)
    for module in ("place_order", "orderstatus", "positionbook"):
        monkeypatch.setattr(
            f"services.{module}_service.get_auth_token_broker",
            lambda *a, **k: ("tok", None, "zerodha")
            if k.get("include_feed_token")
            else ("tok", "zerodha"),
        )
    # A row in every shape the strategy orders. The Analyze toggle is off, and the
    # strategy has no saved mode, so only default-deny sends these to the sandbox.
    monkeypatch.setattr("services.mode_service.get_analyze_mode", lambda: False)
    monkeypatch.setattr("database.strategy_mode_db.get_mode", lambda name: None)
    rows = [
        ("RGAPX", "NSE", "EQ", 0.0, "", 1),
        (f"RGAPX{CODE}FUT", "NFO", "FUT", 0.0, EXPIRY, 50),
    ]
    for kind in ("CE", "PE"):
        rows += [
            (f"RGAPX{CODE}{k:g}{kind}", "NFO", kind, k, EXPIRY, 50)
            for k in (80.0, 90.0, 100.0, 110.0, 120.0)
        ]
    for sym, exch, kind, strike, expiry, lot in rows:
        sym_session.add(
            SymToken(
                symbol=sym, brsymbol=sym, name="RGAPX", exchange=exch, brexchange=exch,
                token=sym, expiry=expiry, strike=strike, lotsize=lot, instrumenttype=kind,
                tick_size=0.05,
            )
        )  # fmt: skip
    sym_session.commit()
    sym_session.remove()

    def quote(self, symbol, exchange):
        return {"ltp": 100.0, "bid": 100.0, "ask": 100.0}

    monkeypatch.setattr("sandbox.execution_engine.ExecutionEngine._fetch_quote", quote)
    yield
    sym_session.query(SymToken).filter(SymToken.name == "RGAPX").delete()
    sym_session.commit()
    sym_session.remove()


@pytest.mark.parametrize(
    ("vehicle", "p0930", "p1030", "action"),
    [
        ("futures", 94.0, 94.0, "SELL"),
        ("options", 94.0, 94.0, "BUY"),
        ("cash", 104.0, 105.0, "BUY"),
    ],
)
def test_round_trip_in_the_real_sandbox(sandbox, monkeypatch, vehicle, p0930, p1030, action):
    def no_broker(*a, **k):
        raise AssertionError("a sandbox trade reached the broker")

    monkeypatch.setattr("services.place_order_service.import_broker_module", no_broker)
    w = World(vehicle=vehicle, itm_steps=1)
    real = rg.Seams()
    for seam in ("contracts", "place", "fill", "book_qty", "mode"):
        setattr(w.svc.x, seam, getattr(real, seam))
    w.svc.x.quotes = lambda keys: {
        k: {"ltp": w.px.get(k[0], 100.0), "bid": 100.0, "ask": 100.0, "oi": 1e6} for k in keys
    }
    w.file("RGAPX")
    w.svc.arm()
    w.tick(D1, "09:30", RGAPX=p0930)
    w.tick(D1, "10:30", RGAPX=p1030)
    r = w.rows()["RGAPX"]
    assert (r["status"], r["action"], r["mode"]) == ("open", action, "sandbox"), r
    assert r["entry_price"] == 100.0
    w.tick(D3, "15:14")
    r = w.rows()["RGAPX"]
    assert r["status"] == "closed", r
    assert r["net_pnl"] == pytest.approx(-r["charges_inr"])
    if vehicle != "cash":
        assert rg._book_qty(r["instrument"], "NFO", "NRML") == 0
