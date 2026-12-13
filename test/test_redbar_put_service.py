"""redbar_put: Red Bar S1 short via ITM puts — pure rules, the 09:20 day verdict,
signal scan, entry/exit execution and the journal (temp DB via test/conftest.py),
with fakes at every broker / data seam."""

from datetime import date, datetime, timedelta, timezone

import pytest

import database.redbar_put_db as rdb
import restx_api  # noqa: F401  (imported first, as app.py does — place_order_service <-> restx_api cycle)
from services.redbar_put_service import (
    RedbarPutService,
    exit_decision,
    first_candle,
    nifty_regime,
    pick_itm_put,
    pob_level,
    qualifies,
    red_share,
    resolve_config,
    trade_plan,
    validate_config,
)

IST = timezone(timedelta(hours=5, minutes=30))
DAY = date(2026, 12, 2)  # a Wednesday
TDS = DAY.isoformat()


def ts(hhmm: str) -> datetime:
    h, m = (int(x) for x in hhmm.split(":"))
    return datetime(DAY.year, DAY.month, DAY.day, h, m)


@pytest.fixture(autouse=True)
def _tables():
    rdb.init_db()
    s = rdb.db_session
    for m in (rdb.RedbarTrade, rdb.RedbarDay, rdb.RedbarConfig):
        s.query(m).delete()
    s.commit()
    s.remove()
    yield


# --------------------------------------------------------------------------- #
# pure rules
# --------------------------------------------------------------------------- #
def test_first_candle_and_qualifies():
    c1 = first_candle((ts("09:15"), 100.0, 101.0, 98.0, 98.5, 1000))
    assert c1["red"] and c1["range"] == 3.0
    assert c1["body_pct"] == pytest.approx(-1.5)
    assert qualifies(c1, 0.9)
    assert not qualifies(c1, 2.0)
    green = first_candle((ts("09:15"), 100.0, 102.0, 99.5, 101.0, 1))
    assert not qualifies(green, 0.0)
    assert first_candle(None) is None
    assert pob_level(c1, 0.44) == pytest.approx(98.0 + 0.44 * 3.0)
    assert red_share({"A": c1, "B": green}) == 0.5


def test_nifty_regime_oversold_rules():
    flat = [100.0] * 25
    r = nifty_regime(flat, 3.0)
    assert r["known"] and not r["oversold"] and r["dist20_pct"] == 0.0
    dropped = [100.0] * 20 + [99, 98, 97, 96, 95.5]  # 5-day return -4.5%
    assert nifty_regime(dropped, 3.0)["oversold"]
    assert not nifty_regime(dropped, 0.0)["oversold"]  # 0 = rule off
    assert nifty_regime([], 3.0) == {
        "dist20_pct": None,
        "ret5_pct": None,
        "oversold": False,
        "known": False,
    }


def test_exit_decision_stop_target_breakeven():
    c1 = first_candle((ts("09:15"), 100.0, 101.0, 98.0, 98.5, 1))
    p = trade_plan(c1, 99.0, 2.0)  # risk 2.0, target 95.0
    assert p == {"stock_entry": 99.0, "stock_stop": 101.0, "risk": 2.0, "stock_target": 95.0}
    assert exit_decision(p, 101.2, 1.0) == ("sl", False)
    assert exit_decision(p, 94.9, 1.0) == ("tgt", False)
    assert exit_decision(p, 98.0, 1.0) == (None, False)
    assert exit_decision(p, 96.9, 1.0) == (None, True)  # 1R in favour -> breakeven
    be = {**p, "be_armed": True}
    assert exit_decision(be, 99.0, 1.0) == ("be", False)
    assert exit_decision(p, 96.9, 0.0) == (None, False)  # be_at_r 0 = off
    assert exit_decision(p, None, 1.0) == (None, False)
    assert trade_plan(c1, 101.0, 2.0) is None  # no risk left


def _chain(expiries=("29-DEC-26", "26-JAN-27"), strikes=(90, 95, 100, 105, 110), lot=500):
    return [
        {"symbol": f"AAA{e[-2:]}{e[3:6]}{k}PE", "strike": k, "expiry": e, "lotsize": lot}
        for e in expiries
        for k in strikes
    ]


def test_pick_itm_put_one_strike_above_atm():
    c = pick_itm_put(_chain(), 99.0, TDS, 4, 1)
    assert c["strike"] == 105 and c["expiry"] == "29-DEC-26"
    atm = pick_itm_put(_chain(), 99.0, TDS, 4, 0)
    assert atm["strike"] == 100
    top = pick_itm_put(_chain(), 109.0, TDS, 4, 3)
    assert top["strike"] == 110  # chain shorter than the step -> furthest strike
    # inside 4 days of the December expiry -> the January contract
    late = pick_itm_put(_chain(), 99.0, "2026-12-27", 4, 1)
    assert late["expiry"] == "26-JAN-27"
    assert pick_itm_put([], 99.0, TDS, 4, 1) is None


def test_config_resolve_and_validate(monkeypatch):
    cfg = resolve_config(None)
    assert cfg["max_trades"] == 5 and cfg["min_body_pct"] == 0.9 and cfg["lots"] == 1
    monkeypatch.setenv("REDBAR_MAX_TRADES", "99")
    assert resolve_config(None)["max_trades"] == 20  # env seed clamped
    assert resolve_config({"max_trades": 3})["max_trades"] == 3  # UI row wins
    vals, errs = validate_config({"max_trades": 50, "lots": 2, "pob_frac": None})
    assert errs and "max_trades" in errs[0]
    assert vals == {"lots": 2, "pob_frac": None}


# --------------------------------------------------------------------------- #
# service with fakes
# --------------------------------------------------------------------------- #
class Clock:
    def __init__(self):
        self.dt = datetime(DAY.year, DAY.month, DAY.day, 9, 20, 20, tzinfo=IST)

    def __call__(self):
        return self.dt

    def at(self, hhmmss: str):
        h, m, s = (int(x) for x in hhmmss.split(":"))
        self.dt = self.dt.replace(hour=h, minute=m, second=s)
        return self


class Market:
    """Bars per symbol, quotes, an order book and a position book."""

    def __init__(self):
        self.bars: dict[str, list] = {}
        self.quotes: dict[tuple, dict] = {}
        self.orders: list[dict] = []
        self.place_ok = True
        self.fill_status = "filled"
        self.fill_px: dict[str, float] = {}
        self.book: int | None = None  # None = unreadable; else qty returned
        self.month_net = 0.0
        self._n = 0

    def add_symbol(self, sym, c1, later=()):
        o, h, lo, c = c1
        self.bars[sym] = [(ts("09:15"), o, h, lo, c, 1000)] + [
            (ts(t), *ohlc, 1000) for t, ohlc in later
        ]

    def get_bars(self, sym, d):
        return list(self.bars.get(sym, []))

    def quote_batch(self, keys):
        return {k: dict(self.quotes[k]) for k in keys if k in self.quotes}

    def place(self, order):
        self._n += 1
        oid = f"OID{self._n}"
        self.orders.append({**order, "orderid": oid})
        if not self.place_ok:
            return {"status": "error", "message": "RMS: blocked"}
        return {"status": "success", "orderid": oid}

    def fill(self, oid):
        o = next(o for o in self.orders if o["orderid"] == oid)
        if self.fill_status != "filled":
            return {"status": self.fill_status, "price": None, "qty": 0, "message": "x"}
        px = self.fill_px.get((o["symbol"], o["action"]), 10.0)
        return {"status": "filled", "price": px, "qty": int(o["quantity"]), "message": None}

    def book_qty(self, sym, exch):
        return self.book


def _svc(clock, mkt, cfg=None, closes=None, paused=False, notes=None):
    notes = notes if notes is not None else []
    config = resolve_config(cfg or {})
    svc = RedbarPutService(
        universe_provider=lambda: sorted(mkt.bars),
        bars_provider=mkt.get_bars,
        history_bars=lambda s, d: [],
        nifty_closes=lambda d: closes if closes is not None else [100.0] * 30,
        quote_batch=mkt.quote_batch,
        put_candidates=lambda s: [{**c, "symbol": c["symbol"].replace("AAA", s)} for c in _chain()],
        order_placer=mkt.place,
        fill_reader=mkt.fill,
        book_qty=mkt.book_qty,
        mode_resolver=lambda: "sandbox",
        notifier=notes.append,
        trading_day_checker=lambda d: True,
        config_reader=lambda: dict(config),
        month_net_reader=lambda m: mkt.month_net,
        now=clock,
        sleep=lambda s: None,
        start_threads=False,
    )
    svc.manual_pause = paused
    return svc


def _red_market():
    """AAA + BBB red qualifiers, CCC green -> red share 2/3."""
    m = Market()
    # AAA: c1 100 -> 98.5 (body -1.5%), level 98 + 0.44*3 = 99.32; 09:25 bar closes 99.0
    m.add_symbol("AAA", (100.0, 101.0, 98.0, 98.5), [("09:20", (98.5, 99.6, 98.6, 99.0))])
    # BBB: c1 200 -> 197 (body -1.5%), level 196+0.44*5=198.2; no break yet
    m.add_symbol("BBB", (200.0, 201.0, 196.0, 197.0), [("09:20", (197.0, 199.5, 197.0, 199.0))])
    m.add_symbol("CCC", (50.0, 51.0, 49.8, 50.8))
    m.quotes[("AAA26DEC105PE", "NFO")] = {"ltp": 7.0, "bid": 6.9, "ask": 7.1, "oi": 600_000}
    m.quotes[("BBB26DEC110PE", "NFO")] = {"ltp": 1.0, "bid": 0.9, "ask": 1.1, "oi": 600_000}
    m.fill_px[("AAA26DEC105PE", "BUY")] = 7.1
    return m


def test_arm_tradeable_day_and_journal():
    clock, mkt = Clock(), _red_market()
    svc = _svc(clock, mkt)
    res = svc.arm()
    assert res["tradeable"] and res["qualifiers"] == 2
    assert svc.day["red_share"] == pytest.approx(2 / 3)
    day = rdb.recent_days()[0]
    assert day.trade_date == TDS and day.tradeable == 1 and day.qualifiers == 2


@pytest.mark.parametrize(
    "setup, reason",
    [
        ({"cfg": {"min_red_share": 0.9}}, "red_share_below_min"),
        ({"closes": [100.0] * 25 + [99, 98, 97, 96, 95]}, "nifty_oversold"),
        ({"month_net": -60_000.0}, "monthly_stop"),
    ],
)
def test_arm_day_filters(setup, reason):
    clock, mkt = Clock(), _red_market()
    mkt.month_net = setup.get("month_net", 0.0)
    svc = _svc(clock, mkt, cfg=setup.get("cfg"), closes=setup.get("closes"))
    assert svc.arm()["skip_reason"] == reason
    assert svc.scan.__self__ is svc
    clock.at("09:25:20")
    assert svc.scan()["status"] == "not_tradeable"
    assert mkt.orders == []


def test_scan_enters_itm_put_and_target_exit_prices_trade():
    clock, mkt = Clock(), _red_market()
    svc = _svc(clock, mkt)
    svc.arm()
    clock.at("09:25:20")
    out = svc.scan()
    assert out["entered"] == 1
    assert mkt.orders[0] == {
        "symbol": "AAA26DEC105PE",
        "exchange": "NFO",
        "action": "BUY",
        "quantity": 500,
        "orderid": "OID1",
    }
    row = rdb.trades_for_date(TDS)[0]
    assert row.status == "open" and row.fill == "real"
    assert row.entry_quote == 7.0 and row.entry_price == 7.1  # quote and fill kept apart
    assert row.stock_entry == 99.0 and row.stock_stop == 101.0 and row.stock_target == 95.0
    assert row.strike == 105 and row.lot_size == 500
    # breakeven at 1R (97.0), then the 2R target (95.0)
    mkt.quotes[("AAA", "NSE")] = {"ltp": 96.9}
    clock.at("09:31:00")
    svc.poll_once()
    assert rdb.get_trade(row.id).be_armed == 1
    mkt.quotes[("AAA", "NSE")] = {"ltp": 94.8}
    mkt.fill_px[("AAA26DEC105PE", "SELL")] = 11.0
    mkt.book = 500
    clock.at("09:40:00")
    assert svc.poll_once()["exits"] == 1
    r = rdb.get_trade(row.id)
    assert r.status == "closed" and r.exit_reason == "tgt" and r.exit_price == 11.0
    assert r.gross_pnl == pytest.approx((11.0 - 7.1) * 500)
    assert r.charges_inr and r.charges_inr > 40
    assert rdb.net_pnl_of_row(r) == pytest.approx(r.gross_pnl - r.charges_inr)
    assert r.shadow_gross == pytest.approx((99.0 - 94.8) * 500)
    assert mkt.orders[-1]["action"] == "SELL"


def test_stop_loss_exit_and_book_flat_guard():
    clock, mkt = Clock(), _red_market()
    svc = _svc(clock, mkt)
    svc.arm()
    clock.at("09:25:20")
    svc.scan()
    row = rdb.trades_for_date(TDS)[0]
    mkt.quotes[("AAA", "NSE")] = {"ltp": 101.5}
    mkt.book = 0  # affirmatively flat -> never send a SELL
    clock.at("09:33:00")
    svc.poll_once()
    r = rdb.get_trade(row.id)
    assert r.status == "error" and "flat" in r.error_message
    assert [o["action"] for o in mkt.orders] == ["BUY"]


def test_unreadable_book_still_sells_on_stop():
    clock, mkt = Clock(), _red_market()
    svc = _svc(clock, mkt)
    svc.arm()
    clock.at("09:25:20")
    svc.scan()
    mkt.quotes[("AAA", "NSE")] = {"ltp": 101.5}
    mkt.fill_px[("AAA26DEC105PE", "SELL")] = 4.0
    mkt.book = None
    clock.at("09:33:00")
    svc.poll_once()
    r = rdb.trades_for_date(TDS)[0]
    assert r.status == "closed" and r.exit_reason == "sl"
    assert rdb.net_pnl_of_row(r) < 0


def test_refused_entry_is_paper_and_spends_a_slot():
    clock, mkt = Clock(), _red_market()
    mkt.place_ok = False
    notes = []
    svc = _svc(clock, mkt, notes=notes)
    svc.arm()
    clock.at("09:25:20")
    svc.scan()
    r = rdb.trades_for_date(TDS)[0]
    assert r.status == "rejected" and r.fill == "paper"
    assert rdb.net_pnl_of_row(r) is None
    assert svc.day["attempts"] == 1
    assert any("refused" in n for n in notes)


def test_post_ack_rejection_is_paper():
    clock, mkt = Clock(), _red_market()
    mkt.fill_status = "rejected"
    svc = _svc(clock, mkt)
    svc.arm()
    clock.at("09:25:20")
    svc.scan()
    r = rdb.trades_for_date(TDS)[0]
    assert r.status == "rejected" and r.fill == "paper"
    assert svc.day["positions"] == {}


def test_max_trades_oi_and_stale_skips():
    clock, mkt = Clock(), _red_market()
    # BBB breaks at the 09:25 bar too; its put is OI-thin; max_trades 1
    mkt.bars["BBB"].append((ts("09:25"), 199.0, 199.0, 197.0, 197.5, 1))
    svc = _svc(clock, mkt, cfg={"max_trades": 1})
    svc.arm()
    clock.at("09:30:20")
    svc.scan()
    rows = {r.symbol: r for r in rdb.trades_for_date(TDS)}
    # AAA's bar (09:20-09:25) closed earlier -> it is first; BBB hits the cap
    assert rows["AAA"].status == "open"
    assert rows["BBB"].status == "skipped" and rows["BBB"].reason == "max_trades"

    clock2, mkt2 = Clock(), _red_market()
    mkt2.quotes[("AAA26DEC105PE", "NFO")]["oi"] = 100 * 500  # 100 lots < 500
    svc2 = _svc(clock2, mkt2)
    rdb.db_session.query(rdb.RedbarTrade).delete()
    rdb.db_session.commit()
    svc2.arm()
    clock2.at("09:25:20")
    svc2.scan()
    r = rdb.trades_for_date(TDS)[0]
    assert r.status == "skipped" and r.reason == "oi_below_broker_min" and mkt2.orders == []

    clock3, mkt3 = Clock(), _red_market()
    rdb.db_session.query(rdb.RedbarTrade).delete()
    rdb.db_session.commit()
    svc3 = _svc(clock3, mkt3)
    svc3.arm()
    clock3.at("09:45:20")  # the 09:20-09:25 break is 20 min old
    svc3.scan()
    r = rdb.trades_for_date(TDS)[0]
    assert r.status == "skipped" and r.reason == "stale_signal" and mkt3.orders == []


def test_paused_signal_is_journalled_not_traded():
    clock, mkt = Clock(), _red_market()
    svc = _svc(clock, mkt, paused=True)
    svc.arm()
    clock.at("09:25:20")
    svc.scan()
    r = rdb.trades_for_date(TDS)[0]
    assert r.status == "skipped" and r.reason == "paused" and mkt.orders == []


def test_flatten_at_1514_and_summary():
    clock, mkt = Clock(), _red_market()
    notes = []
    svc = _svc(clock, mkt, notes=notes)
    svc.arm()
    clock.at("09:25:20")
    svc.scan()
    mkt.quotes[("AAA", "NSE")] = {"ltp": 98.0}
    mkt.quotes[("AAA26DEC105PE", "NFO")]["ltp"] = 8.0
    mkt.fill_px[("AAA26DEC105PE", "SELL")] = 7.9
    clock.at("15:14:00")
    assert svc.flatten()["exited"] == 1
    r = rdb.trades_for_date(TDS)[0]
    assert r.exit_reason == "time" and r.exit_quote == 8.0 and r.exit_price == 7.9
    clock.at("15:35:00")
    s = svc.run_eod_summary()
    assert s["closed"] == 1 and s["net_pnl"] == pytest.approx(rdb.net_pnl_of_row(r))
    assert any("redbar_put" in n for n in notes)


def test_restart_rehydrates_without_re_entering():
    clock, mkt = Clock(), _red_market()
    svc = _svc(clock, mkt)
    svc.arm()
    clock.at("09:25:20")
    svc.scan()
    assert len(mkt.orders) == 1
    # a fresh process (restart) at 09:30:20 — boot catch-up arms, then scans
    svc2 = _svc(clock.at("09:30:20"), mkt)
    svc2.arm()
    assert len(svc2.day["positions"]) == 1 and svc2.day["attempts"] == 1
    svc2.scan()
    assert len(mkt.orders) == 1  # AAA not traded twice
    mkt.quotes[("AAA", "NSE")] = {"ltp": 101.5}
    mkt.fill_px[("AAA26DEC105PE", "SELL")] = 4.0
    svc2.poll_once()
    assert rdb.trades_for_date(TDS)[0].status == "closed"


def test_pending_exit_is_reconciled_at_summary():
    clock, mkt = Clock(), _red_market()
    svc = _svc(clock, mkt)
    svc.arm()
    clock.at("09:25:20")
    svc.scan()
    mkt.quotes[("AAA", "NSE")] = {"ltp": 101.5}
    mkt.fill_status = "pending"
    clock.at("09:33:00")
    svc.poll_once()
    r = rdb.trades_for_date(TDS)[0]
    assert r.status == "open" and r.exit_order_id and r.exit_price is None
    mkt.fill_status = "filled"
    mkt.fill_px[("AAA26DEC105PE", "SELL")] = 4.0
    clock.at("15:35:00")
    svc.run_eod_summary()
    r = rdb.trades_for_date(TDS)[0]
    assert r.status == "closed" and r.exit_price == 4.0 and r.charges_inr


def test_month_stop_blocks_later_entries():
    clock, mkt = Clock(), _red_market()
    mkt.bars["BBB"].append((ts("09:30"), 199.0, 199.0, 197.0, 197.5, 1))
    svc = _svc(clock, mkt, cfg={"monthly_stop_inr": 1000})
    svc.arm()
    clock.at("09:25:20")
    svc.scan()
    mkt.quotes[("AAA", "NSE")] = {"ltp": 101.5}
    mkt.fill_px[("AAA26DEC105PE", "SELL")] = 4.0
    mkt.month_net = -1550.0
    clock.at("09:33:00")
    svc.poll_once()
    assert svc.day["month_stopped"]
    clock.at("09:35:20")
    svc.scan()
    bbb = [r for r in rdb.trades_for_date(TDS) if r.symbol == "BBB"][0]
    assert bbb.status == "skipped" and bbb.reason == "monthly_stop"


def test_get_status_is_json_safe():
    import json

    clock, mkt = Clock(), _red_market()
    svc = _svc(clock, mkt)
    svc.arm()
    clock.at("09:25:20")
    svc.scan()
    st = svc.get_status()
    json.dumps(st, default=str)
    assert st["tradeable"] and st["positions"][0]["opt_symbol"] == "AAA26DEC105PE"
    assert {q["symbol"] for q in st["qualifiers"]} == {"AAA", "BBB"}


def test_refused_exit_stays_open_and_retries_after_a_minute():
    clock, mkt = Clock(), _red_market()
    notes = []
    svc = _svc(clock, mkt, notes=notes)
    svc.arm()
    clock.at("09:25:20")
    svc.scan()
    mkt.quotes[("AAA", "NSE")] = {"ltp": 101.5}
    mkt.place_ok = False
    clock.at("09:33:00")
    svc.poll_once()
    assert rdb.trades_for_date(TDS)[0].status == "open"
    assert any("EXIT" in n for n in notes)
    mkt.place_ok = True
    mkt.fill_px[("AAA26DEC105PE", "SELL")] = 4.0
    clock.at("09:33:20")
    svc.poll_once()  # inside the retry gap: nothing sent
    assert [o["action"] for o in mkt.orders].count("SELL") == 1
    clock.at("09:34:05")
    svc.poll_once()
    assert rdb.trades_for_date(TDS)[0].status == "closed"
    # the 15:14 flatten finds nothing left to sell
    clock.at("15:14:00")
    assert svc.flatten()["status"] == "flat"
    assert [o["action"] for o in mkt.orders].count("SELL") == 2
