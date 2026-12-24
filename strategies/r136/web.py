"""Authenticated OpenAlgo panel and loopback-only paper test host."""

import argparse
import secrets
from pathlib import Path

from flask import Blueprint, Flask, abort, jsonify, redirect, render_template, request, url_for

from .runner import Book, configure, tick
from .settings import DEFAULTS, GROUPS, MODES


def register(app, path, local=False):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    book = Book(path)
    app.extensions["r136"] = book
    bp = Blueprint(
        "r136", __name__, url_prefix="/r136", template_folder="templates", static_folder="assets"
    )

    @bp.before_request
    def check():
        if local:
            if request.host.split(":")[0] != "127.0.0.1" or request.remote_addr != "127.0.0.1":
                abort(403)
        else:
            from utils.session import is_session_valid

            if not is_session_valid():
                abort(403)

    @bp.after_request
    def private(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Frame-Options"] = "DENY"
        return response

    @bp.get("/status")
    def status():
        s = book.access()
        cur = s["current"]
        feed = app.extensions.get("r136_feed")
        return jsonify(
            enabled=s["enabled"],
            heartbeat=s.get("heartbeat"),
            status=s["status"],
            account=s["account"],
            mode=s["settings"]["mode"],
            position=cur and cur.get("fill"),
            count=len(s["history"]),
            last_quote=feed.last_quote if feed else None,
            symbol=cur and cur["pick"]["symbol"],
        )

    @bp.route("/", methods=["GET", "POST"])
    def panel():
        error = None
        if request.method == "POST":
            try:
                values = {
                    k: (request.form[k] if isinstance(v, str) else float(request.form[k]))
                    for k, v in DEFAULTS.items()
                }
                body = {
                    "settings": values,
                    "revision": int(request.form["revision"]),
                    "enabled": "enabled" in request.form,
                }
                book.access(lambda s: configure(s, body))
                return redirect(url_for("r136.panel", saved=1), 303)
            except (ValueError, TypeError, KeyError, OverflowError) as exc:
                error = str(exc)
        s = book.access()
        return render_template(
            "r136.html", s=s, groups=GROUPS, modes=MODES, error=error
        ), 400 if error else 200

    app.register_blueprint(bp)
    return book


def schedule(app, scheduler, connection=None):
    from apscheduler.jobstores.memory import MemoryJobStore

    try:
        scheduler.add_jobstore(MemoryJobStore(), alias="r136_memory")
    except ValueError:
        if not scheduler.get_job("r136_paper"):
            raise
    from .feed import MinuteFeed

    observer = app.extensions.setdefault("r136_feed", MinuteFeed())
    scheduler.add_job(
        tick if connection else observer.poll,
        "interval",
        seconds=20,
        args=[app.extensions["r136"], connection] if connection else [app.extensions["r136"]],
        id="r136_paper",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
        jobstore="r136_memory",
    )


def main():
    from apscheduler.schedulers.background import BackgroundScheduler
    from flask_wtf.csrf import CSRFProtect
    from werkzeug.serving import make_server

    from .feed import LocalMarket, MinuteFeed, subscribe

    parser = argparse.ArgumentParser()
    parser.add_argument("--book", type=Path, required=True)
    parser.add_argument("--feed", type=Path, required=True)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--enable", action="store_true")
    args = parser.parse_args()
    if not args.feed.is_file():
        parser.error("Missing Historify database")
    app = Flask(__name__)
    app.secret_key = secrets.token_hex(32)
    CSRFProtect(app)
    book = register(app, args.book, local=True)
    server = make_server("127.0.0.1", args.port, app, threaded=True)

    market = LocalMarket(args.feed)
    feed = MinuteFeed(market.open)
    app.extensions["r136_feed"] = feed
    subscribe(feed)
    connect = feed.connection

    if args.enable:
        book.access(lambda s: s.update(enabled=True))
    tick(book, connect)
    scheduler = BackgroundScheduler()
    schedule(app, scheduler, connect)
    scheduler.add_job(market.refresh, "cron", hour=8, timezone="Asia/Kolkata")
    scheduler.start()
    try:
        server.serve_forever()
    finally:
        scheduler.shutdown()


if __name__ == "__main__":
    main()
