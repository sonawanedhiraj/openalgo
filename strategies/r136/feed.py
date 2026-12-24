"""Supplement Historify with closed scanner bars without writing to market_data."""

import threading
from contextlib import contextmanager

import pandas as pd

from .runner import IST


class MinuteFeed:
    def __init__(self, source=None):
        self.source = source
        self.lock = threading.Lock()
        self.builders = {}
        self.rows = {}
        self.day = None
        self.last_quote = None

    def ingest(self, symbol, event):
        from services.bar_aggregator import BarBuilder

        if not event.get("cumulative_volume"):
            return
        self.last_quote = event["ts"].isoformat(timespec="seconds")
        day = event["ts"].date()
        if day != self.day:
            if self.day and day < self.day:
                return
            with self.lock:
                self.day = day
                self.rows.clear()
                self.builders.clear()
        if symbol not in self.builders:
            self.builders[symbol] = BarBuilder(symbol, "1m", on_bar=self.append)
        self.builders[symbol].on_tick(event)

    def append(self, b):
        stamp = int(b["ts"].replace(tzinfo=IST).timestamp())
        with self.lock:
            self.rows[b["symbol"], stamp] = (
                b["symbol"],
                stamp,
                b["open"],
                b["high"],
                b["low"],
                b["close"],
                b["volume"],
            )

    @contextmanager
    def connection(self):
        if self.source is None:
            from database.historify_db import get_connection
        else:
            get_connection = self.source
        with self.lock:
            rows = list(self.rows.values())
        with get_connection() as db:
            if rows:
                df = pd.DataFrame(
                    rows, columns=["symbol", "timestamp", "open", "high", "low", "close", "volume"]
                )
                db.register("r136_ticks", df)
                db.execute("""create temp view r136_market as
     select symbol,timestamp,open,high,low,close,volume,exchange,interval from market_data
     union all select r.*, 'NSE','1m' from r136_ticks r anti join
     (select symbol,timestamp from market_data where timestamp>=(select min(timestamp) from r136_ticks) and exchange='NSE' and interval='1m') h
     using (symbol,timestamp)""")
            else:
                db.execute("create temp view r136_market as select * from market_data")
            yield db

    def poll(self, book):
        from services.scanner_service import get_scanner_service

        scanner = get_scanner_service()
        from .live import run
        from .routing import selected

        state = selected(book.access())
        if scanner is not None:
            scanner.paper_minute_observer = (
                self.ingest if state["enabled"] or state["current"] else None
            )
        run(book, self.connection)


class LocalMarket:
    """Use read-only Historify and a prior-session cache while another process holds its lock."""

    def __init__(self, path):
        import duckdb

        self.path = str(path)
        self.cache = duckdb.connect()
        self.ready = False
        self.warm()

    def warm(self):
        import duckdb

        if self.ready:
            return
        try:
            self.refresh()
        except duckdb.IOException:
            self.ready = False

    def refresh(self):
        import duckdb

        with duckdb.connect(self.path, read_only=True) as conn:
            conn.execute("set threads=2")
            frame = conn.execute("""select symbol,exchange,interval,timestamp,open,high,low,close,volume from market_data
    where timestamp>=epoch(current_date-60) and ((exchange='NSE' and interval='1m') or
    (exchange='NSE_INDEX' and symbol='NIFTY' and interval='D'))""").df()
        self.cache.register("snapshot", frame)
        self.cache.execute("create or replace table market_data as select * from snapshot")
        self.cache.unregister("snapshot")
        self.ready = True

    @contextmanager
    def open(self):
        import duckdb

        try:
            conn = duckdb.connect(self.path, read_only=True)
        except duckdb.IOException:
            if not self.ready:
                raise ValueError("Historify is locked. Waiting for warmup data.") from None
            conn = self.cache.cursor()
        with conn:
            yield conn


def subscribe(feed):
    import json
    import logging
    import os

    import zmq

    if os.getenv("LOG_FORMAT") == "json":
        os.environ.pop("LOG_FORMAT")
    os.environ["DATABASE_URL"] = "sqlite:///:memory:"
    from services.scanner_service import _DEFAULT_ZMQ_ENDPOINT, _normalize_tick, _parse_topic

    sock = zmq.Context.instance().socket(zmq.SUB)
    sock.setsockopt(zmq.SUBSCRIBE, b"NSE_")
    sock.connect(_DEFAULT_ZMQ_ENDPOINT)

    def listen():
        while True:
            try:
                topic, data = sock.recv_multipart()
                parsed = _parse_topic(topic.decode())
                if not parsed or parsed[0] != "NSE":
                    continue
                event = _normalize_tick(json.loads(data))
                if event and event["cumulative_volume"] > 0:
                    feed.ingest(parsed[1], event)
            except Exception:
                logging.exception("R136 paper tick unavailable")

    threading.Thread(target=listen, name="r136_quotes", daemon=True).start()
