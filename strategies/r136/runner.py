"""Persist decisions and fill each closed minute once. No broker imports."""

import json
import sqlite3
from contextlib import closing
from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pandas as pd

from .engine import account, fill, rebalance, settle
from .settings import DEFAULTS, config
from .signals import scan

IST = ZoneInfo("Asia/Kolkata")


def initial():
    return {
        "settings": DEFAULTS.copy(),
        "enabled": False,
        "account": account(config(DEFAULTS)),
        "current": None,
        "status": "Disabled",
        "history": [],
        "revision": 0,
    }


class Book:
    def __init__(self, path):
        self.path = path
        with closing(sqlite3.connect(path)) as db:
            db.execute(
                "create table if not exists paper(id integer primary key,data text not null)"
            )
            db.execute("insert or ignore into paper values(1,?)", (json.dumps(initial()),))
            db.commit()

    def access(self, fn=None):
        with closing(sqlite3.connect(self.path, timeout=30)) as db:
            if fn:
                db.execute("begin immediate")
            s = json.loads(db.execute("select data from paper where id=1").fetchone()[0])
            if fn:
                fn(s)
                db.execute("update paper set data=? where id=1", (json.dumps(s, allow_nan=False),))
                db.commit()
            return s


def configure(s, body):
    if body.get("revision") != s["revision"]:
        raise ValueError("Settings changed. Reload first.")
    values = body["settings"]
    c = config(values)
    if type(body["enabled"]) is not bool:
        raise ValueError("Invalid enabled flag")
    if c.capital != s["settings"]["capital"]:
        if s["history"] or s["current"]:
            raise ValueError("Initial capital locked after first signal")
        s["account"] = account(c)
    if not s["current"] and (
        c.mode != s["settings"]["mode"] or c.capital_ceiling != s["settings"]["capital_ceiling"]
    ):
        s["account"].update(period=None, opening=s["account"]["cash"])
    s.update(settings=values, enabled=body["enabled"], revision=s["revision"] + 1)


def advance(s, db, now, execute=None):
    today = now.date().isoformat()
    day = pd.Timestamp(today)
    minute = now.hour * 60 + now.minute - 555
    cur = s["current"]
    if cur and cur["date"] != today:
        s["status"] = "Review required: unresolved prior session"
        return
    if not cur and not s["enabled"]:
        s["status"] = "Disabled"
        return
    c = config(cur["settings"] if cur else s["settings"])
    if not cur and s.get("done") == today:
        return
    if not cur and (
        now.weekday() >= 5
        or minute < c.opening_minutes
        or minute > c.recovery_minutes + c.entry_delay
    ):
        if minute < c.opening_minutes or now.weekday() >= 5:
            s["status"] = "Waiting for NSE opening"
        elif "unavailable" not in s["status"]:
            s["status"] = "Entry window closed"

        return
    a = s["account"]
    if not cur:
        risk = rebalance(a, day, c)
        if risk <= 0 or a["cash"] <= 0:
            s["status"] = "Paused for drawdown review"
            return
        pick = scan(db, day, minute, c)
        if not pick:
            if minute >= c.recovery_minutes:
                s["done"] = today
            s["status"] = "No opening signal"
            return
        if minute > pick["stage"] + c.entry_delay:
            s.update(done=today, status="Missed entry window")
            return
        cur = {
            "date": today,
            "settings": s["settings"].copy(),
            "risk": risk,
            "pick": pick,
            "bars": [],
        }
        s["current"] = cur
    r = SimpleNamespace(**cur["pick"])
    start = day.value // 10**9 + 13500
    end = min(c.cutoff, minute)
    data = db.execute(
        """select (timestamp%86400-13500)//60 as m,open,high,low,close,volume from r136_market
 where exchange='NSE' and interval='1m' and symbol=? and timestamp>=? and timestamp<? and timestamp%60=0 order by timestamp""",
        [r.symbol, start + len(cur["bars"]) * 60, start + end * 60],
    ).fetchall()
    for row in data:
        if row[0] != len(cur["bars"]):
            break
        cur["bars"].append(row)
    if len(cur["bars"]) <= r.stage or (len(cur["bars"]) < end and minute >= c.cutoff):
        s["status"] = (
            "Missing minutes: review feed" if minute >= c.cutoff else "Waiting for completed bars"
        )
        return
    tape = [
        SimpleNamespace(m=m, open=o, high=h, low=low, close=p, volume=v)
        for m, o, h, low, p, v in cur["bars"]
    ]
    if execute:
        if len(tape) != end:
            s["status"] = "Missing minute data. Review live position."
            return
        execute(s, r, tape, minute, c)
        return
    z = fill(r, tape, a["size"], cur["risk"], c)
    cur["fill"] = z
    if len(tape) < end:
        s["status"] = "Waiting for missing minutes"
        return
    if a["cash"] + z["room"] < 0 or (z["left"] and minute >= c.cutoff):
        s["status"] = "Review required: margin or residual shares"
        return
    if z["left"] or (
        not z["qty"] and minute < r.stage + c.entry_delay + c.entry_window and z["desired"]
    ):
        s["status"] = "Monitoring paper position" if z["left"] else "Working paper entry"
        return
    settle(a, z)
    if c.mode != s["settings"]["mode"] or c.capital_ceiling != s["settings"]["capital_ceiling"]:
        a.update(period=None, opening=a["cash"])
    s["history"].append(
        dict(date=today, **cur["pick"], **z, settings=cur["settings"], balance=a.copy())
    )
    s.update(current=None, done=today, status="Settled" if z["qty"] else "Skipped")


def tick(book, connection):
    now = datetime.now(IST)

    def update(s):
        s["heartbeat"] = now.isoformat(timespec="seconds")
        minute = now.hour * 60 + now.minute - 555
        if not s["current"] and (
            not s["enabled"]
            or minute < 0
            or minute >= 375
            or s.get("done") == now.date().isoformat()
        ):
            s["status"] = (
                "Disabled"
                if not s["enabled"]
                else s["status"]
                if s.get("done") == now.date().isoformat()
                else "Waiting for NSE opening"
            )
            return
        with connection() as db:
            advance(s, db, now)

    try:
        book.access(update)
    except Exception as exc:
        msg = str(exc) if isinstance(exc, ValueError) else type(exc).__name__
        book.access(
            lambda s: s.update(
                status="Feed or engine unavailable: " + msg,
                heartbeat=now.isoformat(timespec="seconds"),
            )
        )
