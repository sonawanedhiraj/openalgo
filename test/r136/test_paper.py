import re
import secrets
from datetime import datetime
from types import SimpleNamespace

import pandas as pd
import pytest
from flask import Flask
from flask_wtf.csrf import CSRFProtect

from strategies.r136 import runner
from strategies.r136.engine import account, fill, rebalance
from strategies.r136.settings import DEFAULTS, config
from strategies.r136.web import register


def test_settings(tmp_path):
    app = Flask(__name__)
    app.secret_key = secrets.token_hex(32)
    CSRFProtect(app)
    book = register(app, tmp_path / "test.db", local=True)
    client = app.test_client()
    url = "http://127.0.0.1/r136/"
    assert client.get("http://host.invalid/r136/").status_code == 403
    html = client.get(url).text
    for key in DEFAULTS:
        assert f'name="{key}"' in html
    data = dict(DEFAULTS, revision=0, mode="Adaptive monthly", enabled="on")
    assert client.post(url, data=data).status_code == 400
    data["csrf_token"] = re.search('name="csrf_token" value="([^"]+)"', html)[1]
    assert client.post(url, data=data).status_code == 303
    assert book.access()["enabled"]
    assert client.post(url, data=data).status_code == 400
    assert client.post(url, data=dict(data, mode="live", revision=1)).status_code == 400
    assert book.access()["settings"]["mode"] == "Adaptive monthly"


@pytest.mark.parametrize(
    "key,value",
    [
        ("participation", 2),
        ("risk", float("nan")),
        ("thresholds", "bad"),
        ("opening_minutes", 20),
        ("pause_at", 0.02),
    ],
)
def test_invalid(key, value):
    with pytest.raises(ValueError):
        config({**DEFAULTS, key: value})


def test_partial_and_pause():
    c = config(DEFAULTS)
    a = account(c)
    rebalance(a, pd.Timestamp("2026-01-01"), c)
    a.update(cash=600000, peak=600000)
    rebalance(a, pd.Timestamp("2026-02-02"), c)
    assert (a["size"], a["bank"]) == (550000, 50000)
    a["cash"] = 400000
    assert (
        rebalance(a, pd.Timestamp("2026-02-03"), config(dict(DEFAULTS, mode="Adaptive monthly")))
        == 0
    )


def test_paper_restart(monkeypatch, tmp_path):
    path = tmp_path / "paper.db"
    book = runner.Book(path)
    book.access(lambda s: s.update(enabled=True))
    pick = {"symbol": "TEST", "side": "short", "stage": 5, "level": 1}
    monkeypatch.setattr(runner, "scan", lambda *args: pick)

    class Feed:
        def execute(self, sql, params):
            self.rows = [
                (m, 100, 100.1, 99.9, 100, 100000)
                for m in range((params[1] % 86400 - 13500) // 60, (params[2] % 86400 - 13500) // 60)
            ]
            return self

        def fetchall(self):
            return self.rows

    def step(h, m):
        return runner.Book(path).access(
            lambda s: runner.advance(s, Feed(), datetime(2026, 12, 21, h, m))
        )

    step(9, 20)
    assert step(9, 22)["current"]["fill"]["left"] == 2500
    book.access(lambda s: s.update(enabled=False))
    assert len(step(14, 31)["history"]) == 1
    assert len(step(14, 32)["history"]) == 1
    assert book.access()["account"]["cash"] < 500000


def test_zero_volume():
    tape = [
        SimpleNamespace(m=m, open=100, close=100, high=101, low=99, volume=0) for m in range(20)
    ]
    z = fill(SimpleNamespace(side="long", stage=5, level=1), tape, 500000, 0.04, config(DEFAULTS))
    assert z["qty"] == z["fee"] == 0


def test_scheduler(tmp_path):
    from apscheduler.schedulers.background import BackgroundScheduler

    from strategies.r136.web import schedule

    app = Flask(__name__)
    register(app, tmp_path / "test.db", local=True)
    scheduler = BackgroundScheduler()
    scheduler.start(paused=True)
    try:
        schedule(app, scheduler)
        schedule(app, scheduler)
        job = scheduler.get_job("r136_paper")
        assert job.max_instances == 1
        assert len(scheduler.get_jobs()) == 1
    finally:
        scheduler.shutdown()


def test_feed_merges_only_missing_bars():
    from contextlib import contextmanager

    import duckdb

    from strategies.r136.feed import MinuteFeed

    @contextmanager
    def connection():
        with duckdb.connect() as db:
            db.execute("""create table market_data as select 'EQ' symbol, 1::bigint as timestamp,
             1 as open,2 high,1 low,2 as close,100 volume,'NSE' exchange,'1m' as interval""")
            yield db

    feed = MinuteFeed(connection)
    feed.rows = {1: ("EQ", 1, 1, 2, 1, 2, 101), 2: ("EQ", 2, 1, 2, 1, 2, 200)}
    with feed.connection() as db:
        assert db.execute("select sum(volume) from r136_market").fetchone()[0] == 300
        assert db.execute("select count(*) from market_data").fetchone()[0] == 1
