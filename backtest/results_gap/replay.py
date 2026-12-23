"""Replay a past results season through the real results_gap service (issue #841).

    uv run python backtest/results_gap/replay.py --root <main checkout> --vehicle futures

The clock, NSE feed, price bars, contracts and broker are stand-ins fed from the
R116-R118 research files; every decision is made by the production code against a
throwaway database. Futures are priced at the stock price and options at
intrinsic value plus 1% of the stock, so this checks decisions, not option P&L.
Writes one CSV of trades. No order leaves the script.
"""

from __future__ import annotations

import argparse
import logging
import os
import sqlite3
import sys
import time as clock
from bisect import bisect_left, bisect_right
from datetime import date, datetime, time, timedelta
from pathlib import Path

import duckdb
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import importlib  # noqa: E402

importlib.import_module("utils.config")  # loads .env first, so the next line wins
# In memory, and alive as long as this first connection is.
_KEEP = sqlite3.connect("file:replay?mode=memory&cache=shared", uri=True)
os.environ["DATABASE_URL"] = "sqlite:///file:replay?mode=memory&cache=shared&uri=true"

import database.results_gap_db as db  # noqa: E402
import services.results_gap_service as rg  # noqa: E402
from services.nse_results_feed import parse_results  # noqa: E402

DATA = "outputs/event_driven_2026h2"
FO = "backtest/r85_options/data/fo.duckdb"
MIN = timedelta(minutes=1)


class Market:
    """Prices, filings, contracts and an order book for one replay."""

    def __init__(self, root: Path):
        bars = pd.read_parquet(root / DATA / "bars.parquet").sort_values("ts")
        self.bars = {
            s: list(zip(g.ts.tolist(), g.open.astype(float), g.close.astype(float), strict=True))
            for s, g in bars.groupby("symbol")
        }
        self.times = {s: [b[0] for b in v] for s, v in self.bars.items()}
        nifty = bars[bars.symbol == "NIFTY"]
        day = nifty[nifty.ts.dt.time <= time(15, 29)].groupby(nifty.ts.dt.date)
        self.closes = day.close.last()
        full = nifty.groupby(nifty.ts.dt.date).ts.agg(lambda t: (t.dt.time == time(9, 30)).any())
        self.days = [d for d, ok in full.items() if ok]
        frames = []
        for tape in ("ann_a.duckdb", "ann_b.duckdb"):
            with duckdb.connect(str(root / DATA / tape), read_only=True) as c:
                frames.append(
                    c.execute(
                        'SELECT DISTINCT seq_id, symbol, category AS "desc", '
                        'summary_text AS "attchmntText", '
                        "strftime(announced_at, '%Y-%m-%d %H:%M:%S') AS sort_date FROM announcements"
                    ).df()
                )
        raw = pd.concat(frames).drop_duplicates("seq_id").to_dict("records")
        self.filings = parse_results(raw)
        self.stocks = set(self.bars) - {"NIFTY"}
        with duckdb.connect(str(root / FO), read_only=True) as c:
            self.fo = c.execute(
                "SELECT * FROM fo WHERE date >= ? AND symbol IN (SELECT unnest(?))",
                [min(self.days), sorted(self.stocks)],
            ).df()
        self.fo["kind"] = self.fo.kind.where(self.fo.kind == "FUT", self.fo.opt)
        self.fo["date"] = pd.to_datetime(self.fo.date).dt.date
        self.fo["expiry"] = pd.to_datetime(self.fo.expiry).dt.date
        self.by_stock = dict(list(self.fo.groupby(["symbol", "kind"])))
        self.now = datetime.min
        self.info: dict[str, tuple] = {}
        self.fills: dict[str, dict] = {}
        self.book: dict[str, int] = {}
        self.sent: list[dict] = []

    def price(self, symbol: str) -> float | None:
        """Last trade at the replay clock: the open of the minute, else the last close."""
        times, at = self.times[symbol], self.now.replace(second=0)
        i = bisect_right(times, at) - 1
        if i < 0 or times[i].date() != at.date():
            return None
        return self.bars[symbol][i][1 if times[i] == at else 2]

    def contracts(self, stock: str, kind: str) -> list[dict]:
        g = self.by_stock.get((stock, kind))
        if g is None:
            return []
        past = g[g.date < self.now.date()]
        if past.empty:
            return []
        out = []
        for r in past[past.date == past.date.max()].itertuples():
            strike = 0.0 if kind == "FUT" else float(r.strike)
            name = f"{stock}{r.expiry:%d%b%y}{'' if kind == 'FUT' else f'{strike:g}'}{kind}".upper()
            lot = int(r.lot) if r.lot and r.lot == r.lot else 0
            self.info[name] = (stock, kind, strike, r.oi)
            exp = f"{r.expiry:%d-%b-%y}".upper()
            out.append({"symbol": name, "strike": strike, "expiry": exp, "lotsize": lot})
        return out

    def quotes(self, keys: list[tuple[str, str]]) -> dict:
        out = {}
        for sym, exch in keys:
            stock, kind, strike, oi = self.info.get(sym, (sym, None, 0.0, None))
            px = self.price(stock)
            if px is None:
                continue
            if kind in ("CE", "PE"):
                px = max(px - strike if kind == "CE" else strike - px, 0) + 0.01 * px
            out[(sym, exch)] = {"ltp": round(px, 2), "bid": None, "ask": None, "oi": oi}
        return out

    def place(self, order: dict) -> dict:
        key = (order["symbol"], order["exchange"])
        oid = str(len(self.sent) + 1)
        self.sent.append({**order, "at": self.now})
        signed = order["quantity"] * (1 if order["action"] == "BUY" else -1)
        self.book[order["symbol"]] = self.book.get(order["symbol"], 0) + signed
        px = self.quotes([key])[key]["ltp"]
        self.fills[oid] = {"status": "filled", "price": px, "qty": order["quantity"]}
        return {"status": "success", "orderid": oid}

    def bars_1m(self, symbol: str, _exchange: str, start: date, end: date) -> list[tuple]:
        t = self.times[symbol]
        lo = bisect_left(t, datetime.combine(start, time(0)))
        hi = bisect_left(t, min(datetime.combine(end + timedelta(days=1), time(0)), self.now))
        return self.bars[symbol][lo:hi]


def make_service(m: Market, vehicle: str, config=None) -> rg.ResultsGapService:
    days = set(m.days)

    def next_day(d: date) -> date:
        return m.days[bisect_right(m.days, d)] if d < m.days[-1] else d + timedelta(days=1)

    return rg.ResultsGapService(
        rg.Seams(
            feed=lambda a, b: [
                f
                for f in m.filings
                if a <= f["announced_at"].date() <= b and f["announced_at"] <= m.now
            ],
            fno_stocks=lambda: m.stocks,
            bars_1m=m.bars_1m,
            nifty_closes=lambda d: [float(v) for k, v in m.closes.items() if k < d][-42:],
            quotes=m.quotes,
            contracts=m.contracts,
            place=m.place,
            fill=lambda oid: m.fills.get(oid),
            book_qty=lambda s, _e, _p: m.book.get(s, 0),
            mode=lambda: "sandbox",
            notify=lambda _msg: None,
            is_trading_day=lambda d: d in days,
            next_trading_day=next_day,
            config=config or (lambda: rg.resolve_config({"vehicle": vehicle})),
            now=lambda: m.now.replace(tzinfo=rg._IST),
            sleep=lambda _s: None,
        )
    )


def replay(m: Market, vehicle: str, start: date, end: date) -> pd.DataFrame:
    db.init_db()
    svc = make_service(m, vehicle)
    svc.paused = lambda: False
    for d in (d for d in m.days if start <= d <= end):
        m.now = datetime.combine(d, time(9, 20))
        svc.arm()
        rule_minutes = {time(9, 30), time(10, 30)}
        t = datetime.combine(d, time(9, 16, 2))
        while t.time() < time(15, 16):
            if t.time().replace(second=0) in rule_minutes or db.held_trades():
                m.now = t
                svc.tick()
            t += MIN
        m.now = datetime.combine(d, time(15, 45))
        svc.run_eod_summary()
    return pd.DataFrame([db.trade_to_dict(r) for r in db.recent_trades(5000)])


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=Path("."))
    p.add_argument("--vehicle", choices=rg.VEHICLES, required=True)
    p.add_argument("--start", type=date.fromisoformat, default=date(2026, 7, 6))
    p.add_argument("--end", type=date.fromisoformat, default=date(2026, 11, 19))
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    began = clock.monotonic()
    logging.disable(logging.WARNING)
    m = Market(a.root)
    t = replay(m, a.vehicle, a.start, a.end)
    t.to_csv(a.out, index=False)
    print(t.groupby(["status", "reason", "exit_reason"], dropna=False).size().to_string())
    print(
        f"{a.vehicle}: closed {(t.status == 'closed').sum()}, net Rs {t.net_pnl.sum():,.0f}, "
        f"orders {len(m.sent)}, sells in cash without shares "
        f"{sum(v < 0 for v in m.book.values()) if a.vehicle == 'cash' else 'n/a'}, "
        f"{clock.monotonic() - began:.0f}s"
    )


if __name__ == "__main__":
    main()
