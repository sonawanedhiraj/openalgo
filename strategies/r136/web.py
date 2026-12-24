"""Authenticated OpenAlgo panel and loopback-only paper test host."""

import argparse
import secrets
from pathlib import Path

from flask import Blueprint, Flask, abort, jsonify, redirect, render_template, request, url_for

from .guide import describe
from .runner import Book, configure, tick
from .settings import DEFAULTS, GROUPS, MODES


def register(app, path, local=False):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    book = Book(path)
    app.extensions["r136"] = book
    app.extensions["r136_integrated"] = not local
    from .broker import effective
    from .routing import selected

    def view(root):
        return root if local else selected(root)

    def mode(root):
        return "sandbox" if local else root.get("route", "sandbox")

    def render(error=None):
        root = book.access()
        return render_template(
            "r136.html",
            s=view(root),
            guide=describe(view(root)["settings"], mode(root)),
            groups=GROUPS,
            modes=MODES,
            error=error,
            local=local,
            route=mode(root),
            effective="sandbox" if local else effective(),
        ), 400 if error else 200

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
        root = book.access()
        s = view(root)
        cur = s["current"]
        feed = app.extensions.get("r136_feed")
        return jsonify(
            route=mode(root),
            effective="sandbox" if local else effective(),
            enabled=s["enabled"],
            heartbeat=s.get("heartbeat"),
            status=s["status"],
            account=s["account"],
            mode=s["settings"]["mode"],
            position=cur and cur.get("fill"),
            count=len(s["history"]),
            last_quote=feed.last_quote if feed else None,
            history_ready=getattr(app.extensions.get("r136_local_market"), "ready", True),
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

                def save(root):
                    if not local and request.form.get("route") != mode(root):
                        raise ValueError("Mode changed. Reload before saving.")
                    if (
                        mode(root) == "live"
                        and body["enabled"]
                        and (effective() != "live" or request.form.get("confirm") != "LIVE")
                    ):
                        raise ValueError("Confirm LIVE and verify Analyze is off before enabling.")
                    configure(view(root), body)

                book.access(save)
                return redirect(url_for("r136.panel", saved=1), 303)
            except (ValueError, TypeError, KeyError, OverflowError) as exc:
                error = str(exc)
        return render(error)

    if not local:

        @bp.post("/flatten")
        def flatten():
            def request_exit(root):
                cur = root.get("live", {}).get("current")
                if (
                    mode(root) != "live"
                    or not cur
                    or request.form.get("confirm") != "EXIT"
                    or cur["date"] != request.form.get("date")
                    or cur["pick"]["symbol"] != request.form.get("symbol")
                ):
                    raise ValueError("Confirm the current live position before exiting.")
                if effective() != "live" or cur.get("blocked") or cur.get("pending"):
                    raise ValueError("Resolve broker routing or pending orders first.")
                cur["exit"] = True
                root["live"]["enabled"] = False
                root["live"]["revision"] += 1

            try:
                book.access(request_exit)
            except ValueError as exc:
                return render(str(exc))
            return redirect(url_for("r136.panel"), 303)

        @bp.post("/execution")
        def execution():
            from blueprints.strategies_dashboard_api import _flipped_by_label
            from services.strategy_mode_service import flip_mode

            target = request.form.get("target")
            if target not in ("live", "sandbox") or (
                target == "live" and request.form.get("confirm") != "LIVE"
            ):
                return render("Confirm the requested execution mode.")
            result = flip_mode("r136", target, flipped_by=_flipped_by_label())
            if not result.accepted:
                return render(" ".join(result.blockers) or "Mode blocked")
            return redirect(url_for("r136.panel"), 303)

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
    app.extensions["r136_local_market"] = market
    feed = MinuteFeed(market.open)
    app.extensions["r136_feed"] = feed
    subscribe(feed)
    connect = feed.connection

    if args.enable:
        book.access(lambda s: s.update(enabled=True))
    tick(book, connect)
    scheduler = BackgroundScheduler()
    schedule(app, scheduler, connect)
    scheduler.add_job(market.warm, "interval", minutes=2, max_instances=1)
    scheduler.add_job(market.refresh, "cron", hour=8, timezone="Asia/Kolkata")
    scheduler.start()
    try:
        server.serve_forever()
    finally:
        scheduler.shutdown()


if __name__ == "__main__":
    main()
