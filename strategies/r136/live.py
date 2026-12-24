"""Closed-bar live decisions. Commit intents before any external side effect."""

import logging
from datetime import datetime

from . import broker
from .engine import budget_for, fees_for, settle
from .routing import selected
from .runner import IST, advance
from .settings import config


def finish(s):
    cur = s["current"]
    f = cur["fill"]
    sign = 1 if cur["pick"]["side"] == "long" else -1
    f["net"] = sign * (f["received"] - f["paid"]) - f["fee"]
    settle(s["account"], f)
    if any(s["settings"][key] != cur["settings"][key] for key in ("mode", "capital_ceiling")):
        s["account"].update(period=None, opening=s["account"]["cash"])
    s["history"].append(
        dict(
            date=cur["date"],
            **cur["pick"],
            **f,
            orders=cur["orders"],
            settings=cur["settings"],
            balance=s["account"].copy(),
        )
    )
    s.update(current=None, done=cur["date"], status="Broker flat")


def reconcile(s, api):
    cur = s["current"]
    p = cur["pending"]
    if not p.get("id"):
        s["status"] = "Unconfirmed submission. Check broker before manual reconciliation."
        return
    result = api.result(p)
    if result is None:
        s["status"] = "Awaiting broker fill: " + p["id"]
        return
    qty, value = result
    f = cur["fill"]
    expected = f["left"] + (qty if p["entry"] else -qty)
    sign = 1 if cur["pick"]["side"] == "long" else -1
    if api.position(p["symbol"]) != sign * expected:
        s["status"] = "Broker position mismatch. Check orders."
        return
    f["left"] = expected
    f["fee"] += fees_for(config(cur["settings"]), value, p["action"] == "SELL")
    if p["entry"]:
        f["qty"] += qty
        f["paid"] += value
        f["entry"] = f["paid"] / max(1, f["qty"])
    else:
        f["received"] += value
    cur["orders"].append(dict(p, filled=qty, value=value))
    del cur["pending"]
    if not expected:
        finish(s)
    elif not qty and not p["entry"]:
        cur["blocked"] = True
        s["status"] = "Exit unfilled. Review broker position immediately."
    else:
        s["status"] = "Confirmed broker position"


def request_order(s, api, intents, minute, qty, entry):
    cur = s["current"]
    r = cur["pick"]
    buy = r["side"] == "long"
    if api.position(r["symbol"]) != (1 if buy else -1) * cur["fill"]["left"]:
        s["status"] = "Broker position mismatch. Trading held."
        return
    p = {
        "symbol": r["symbol"],
        "action": "BUY" if entry == buy else "SELL",
        "qty": qty,
        "minute": minute,
        "entry": entry,
    }
    cur["pending"] = p
    cur["last_order"] = minute
    s["status"] = "Submitting broker order"
    intents.append(p)


def decide(s, r, tape, minute, c, api, intents):
    cur = s["current"]
    a = s["account"]
    k = r.stage
    start = k + c.entry_delay
    end = start + c.entry_window
    if "fill" not in cur:
        budget = budget_for(r, a["size"], cur["risk"], c, {b.m: b.close for b in tape})
        cur.update(
            orders=[],
            peak=0,
            checked=minute - 1,
            fill={
                "left": 0,
                "qty": 0,
                "paid": 0,
                "received": 0,
                "fee": 0,
                "entry": 0,
                "room": 0,
                "slip": 0,
                "desired": int(budget / tape[k - 1].close),
            },
        )
    f = cur["fill"]
    if minute < start or cur.get("last_order") == minute:
        return
    buy = r.side == "long"
    late = k == c.recovery_minutes
    avg = f["entry"]
    if f["left"]:
        for b in tape[cur["checked"] + 1 :]:
            if b.m < start:
                continue
            if b.m < end:
                hit = (1 if buy else -1) * (b.close - avg) <= -c.early_guard * avg
            elif late:
                hit = b.low <= max(avg, cur["peak"]) * (1 - c.trailing_stop)
                cur["peak"] = max(cur["peak"], b.high)
            elif buy:
                hit = b.low <= avg * (1 - c.stop) or b.high >= avg * (1 + c.long_target)
            else:
                hit = b.high >= avg * (1 + c.stop) or b.low <= avg * (1 - c.short_target)
            if hit:
                cur["exit"] = True
        cur["checked"] = minute - 1
        if cur.get("exit") or minute >= c.exit_minute:
            request_order(s, api, intents, minute, f["left"], False)
            return
    b = tape[-1]
    if minute < end and s["enabled"] and not broker.blocked():
        cap = int(b.volume * c.participation) if b.high > b.low else 0
        remaining = max(0, a["cash"] / c.margin - f["paid"])
        qty = min(f["desired"] - f["qty"], cap, int(remaining / b.close))
        if qty > 0:
            request_order(s, api, intents, minute, qty, True)
            return
    if not f["left"] and (minute >= end or not s["enabled"] or not f["desired"]):
        finish(s)
    else:
        s["status"] = "Monitoring live signal"


def run(book, connection, now=None, api=None):
    api = api or broker.Broker()
    now = now or datetime.now(IST)
    minute = now.hour * 60 + now.minute - 555
    intents = []

    def update(root):
        s = selected(root)
        s["heartbeat"] = now.isoformat(timespec="seconds")
        cur = s["current"]
        if root.get("route") != "live":
            if not cur and not s["enabled"]:
                s["status"] = "Disabled"
                return
            if not cur and (minute < 0 or minute >= 375 or s.get("done") == now.date().isoformat()):
                return
            with connection() as db:
                advance(s, db, now)
            return
        if not cur and not s["enabled"]:
            s["status"] = "Live selected. Entries disabled."
            return
        if broker.effective() != "live":
            s.update(
                enabled=False,
                status="Live routing unavailable. Check broker exposure and Analyze mode.",
            )
            return
        if cur and cur["date"] != now.date().isoformat():
            s["status"] = "Prior session unresolved. Review broker immediately."
            return
        if cur and cur.get("blocked"):
            return
        if cur and "pending" in cur:
            reconcile(s, api)
            return
        if minute < 0 or minute >= 375:
            s["status"] = "Check broker position" if cur else "Waiting for NSE opening"
            return
        if cur and (cur.get("exit") or minute >= config(cur["settings"]).exit_minute):
            left = cur.get("fill", {}).get("left", 0)
            if left:
                request_order(s, api, intents, minute, left, False)
            else:
                s.update(current=None, done=cur["date"], status="No entry")
            return
        if not cur and s.get("done") == now.date().isoformat():
            return
        if not cur and (broker.blocked() or root.get("done") == now.date().isoformat()):
            s["status"] = "Entry held by runtime override or prior sandbox decision"
            return
        with connection() as db:
            advance(s, db, now, lambda *args: decide(*args, api, intents))

    try:
        book.access(update)
        if not intents:
            return

        def send(root):
            s = root["live"]
            p = s["current"]["pending"]
            if root["route"] != "live" or p != intents[0] or p.get("id"):
                return
            if p["entry"] and (not s["enabled"] or broker.blocked()):
                del s["current"]["pending"]
                return
            p["id"] = api.submit(p)
            s["status"] = "Awaiting broker fill: " + p["id"]

        book.access(send)
    except Exception as exc:
        problem = type(exc).__name__
        logging.getLogger(__name__).exception("R136 scheduler failed")
        book.access(
            lambda root: selected(root).update(
                status="Review orders and feed: " + problem,
                heartbeat=now.isoformat(timespec="seconds"),
            )
        )
