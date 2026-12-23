"""Status, settings and pause/resume for the results_gap strategy (issue #841).

Reads and the Settings save accept an API key or a logged-in browser session;
pause and resume need the API key, as in ``blueprints/redbar_put.py``, whose auth
helpers are reused here.
"""

from __future__ import annotations

from flask import Blueprint, jsonify, request

from blueprints import redbar_put as auth
from database import results_gap_db as db
from services.results_gap_service import (
    BOUNDS,
    DEFAULTS,
    STRATEGY_NAME,
    VEHICLES,
    get_service,
    resolve_config,
    validate_config,
)
from utils.logging import get_logger

logger = get_logger(__name__)

results_gap_bp = Blueprint("results_gap_bp", __name__, url_prefix=f"/{STRATEGY_NAME}")


def _error(message: str, code: int):
    return jsonify({"status": "error", "message": message}), code


def _may_read() -> bool:
    return auth._authed() or auth._session_ok()


@results_gap_bp.route("/api/status", methods=["GET"])
def status():
    """Today's filings, what each rule decided, and open trades."""
    if not _may_read():
        return auth._unauthorized()
    svc = get_service()
    if svc is None:
        return _error("results_gap service is not running", 503)
    try:
        return jsonify({"status": "success", "data": svc.get_status()})
    except Exception:
        logger.exception("results_gap status failed")
        return _error("could not read the status", 500)


def _config_payload(row: dict | None) -> dict:
    return {
        "vehicles": VEHICLES,
        "defaults": DEFAULTS,
        "bounds": {
            k: {"min": lo, "max": hi, "integer": typ is int} for k, (lo, hi, typ) in BOUNDS.items()
        },
        "override": row,
        "effective": resolve_config(row),
    }


@results_gap_bp.route("/api/config", methods=["GET", "POST"])
def config():
    """Settings. POST refuses out-of-range values; null returns a field to its default."""
    if not _may_read():
        return auth._unauthorized()
    try:
        if request.method == "GET":
            return jsonify({"status": "success", "data": _config_payload(db.get_config())})
        values, errors = validate_config(request.get_json(silent=True) or {})
        if errors or not values:
            return _error("; ".join(errors) or "no settings in the request", 400)
        row = db.save_config(values, updated_by="api" if auth._authed() else "ui")
        if row is None:
            return _error("the settings could not be saved", 500)
        logger.info("results_gap settings saved: %s", values)
        return jsonify({"status": "success", "data": _config_payload(row)})
    except Exception:
        logger.exception("results_gap config failed")
        return _error("could not read or save the settings", 500)


@results_gap_bp.route("/api/trades", methods=["GET"])
def trades():
    """Recent signals, newest first, including skipped ones."""
    if not _may_read():
        return auth._unauthorized()
    try:
        limit = max(1, min(request.args.get("limit", 50, type=int), 200))
        data = [db.trade_to_dict(r) for r in db.recent_trades(limit)]
        return jsonify({"status": "success", "data": data})
    except Exception:
        logger.exception("results_gap trades failed")
        return _error("could not read the trades", 500)


@results_gap_bp.route("/api/<any(pause, resume):action>", methods=["POST"])
def pause_resume(action: str):
    """Hold or release new entries. Exits always run."""
    if not auth._authed():
        return auth._unauthorized()
    svc = get_service()
    if svc is None:
        return _error("results_gap service is not running", 503)
    return jsonify(getattr(svc, action)())
