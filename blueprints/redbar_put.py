"""Observability + operator-control endpoints for redbar_put.

Additive blueprint over the ``RedbarPutService`` singleton
(services/redbar_put_service.py). URL prefix: ``/redbar_put``.

Auth follows ``blueprints/cas_auction_reversal.py``: mutating endpoints take an
API key (``X-API-KEY`` header / ``apikey`` in body or query); read-only endpoints
(and the Settings save, like cas_ar's) ALSO accept a valid logged-in browser
session. ``@check_session_validity`` is deliberately NOT used — its failure path
revokes broker tokens.
"""

from __future__ import annotations

from flask import Blueprint, jsonify, request

from database.auth_db import verify_api_key
from services.redbar_put_service import (
    BOUNDS,
    DEFAULTS,
    STRATEGY_NAME,
    config_sources,
    get_service,
    resolve_config,
    validate_config,
)
from utils.logging import get_logger

logger = get_logger(__name__)

redbar_put_bp = Blueprint("redbar_put_bp", __name__, url_prefix=f"/{STRATEGY_NAME}")

APPLIES_AT = "next 09:20:20 IST arm"


def _extract_api_key() -> str | None:
    key = request.headers.get("X-API-KEY")
    if not key:
        key = (request.get_json(silent=True) or {}).get("apikey")
    if not key:
        key = request.args.get("apikey")
    return key


def _authed() -> bool:
    key = _extract_api_key()
    return bool(key and verify_api_key(key))


def _session_ok() -> bool:
    try:
        from utils.session import is_session_valid

        return bool(is_session_valid())
    except Exception:
        return False


def _unauthorized():
    return jsonify({"status": "error", "message": "Invalid or missing API key"}), 401


def _service_or_503():
    svc = get_service()
    if svc is None:
        return None, (
            jsonify({"status": "error", "message": "redbar_put service not initialised"}),
            503,
        )
    return svc, None


@redbar_put_bp.route("/api/status", methods=["GET"])
def status():
    """Mode, config, today's day verdict, qualifiers, held puts and skips."""
    if not (_authed() or _session_ok()):
        return _unauthorized()
    svc, err = _service_or_503()
    if err:
        return err
    return jsonify({"status": "success", "data": svc.get_status()})


def _config_payload(row: dict | None) -> dict:
    svc = get_service()
    return {
        "defaults": DEFAULTS,
        "bounds": {
            k: {"min": lo, "max": hi, "integer": typ is int} for k, (lo, hi, typ) in BOUNDS.items()
        },
        "override": row,
        "effective": resolve_config(row),
        "sources": config_sources(row),
        "applies_at": APPLIES_AT,
        # what TODAY's arm actually ran with (None before 09:20:20 / after a restart)
        "day_config": (svc.day.get("config") if svc is not None else None),
    }


@redbar_put_bp.route("/api/config", methods=["GET", "POST"])
def config():
    """UI-editable config.

    GET  -> ``{defaults, bounds, override, effective, sources, applies_at, day_config}``.
    POST -> validate (out-of-range values are REFUSED, never clamped) + upsert the
    single ``redbar_config`` row; ``null`` clears a field back to env/default.
    Applies at the next 09:20:20 IST arm.
    """
    if not (_authed() or _session_ok()):
        return _unauthorized()
    from database.redbar_put_db import get_config, save_config

    try:
        if request.method == "POST":
            body = request.get_json(silent=True) or {}
            values, errors = validate_config(body)
            if errors:
                return (
                    jsonify({"status": "error", "message": "; ".join(errors), "errors": errors}),
                    400,
                )
            if not values:
                return jsonify({"status": "error", "message": "no config fields in body"}), 400
            stored = save_config(values, updated_by="api" if _authed() else "ui")
            if stored is None:
                return jsonify({"status": "error", "message": "config save failed"}), 500
            logger.info("redbar config saved: %s (applies at the %s)", values, APPLIES_AT)
            return jsonify({"status": "success", "data": _config_payload(stored)})
        return jsonify({"status": "success", "data": _config_payload(get_config())})
    except Exception:
        logger.exception("redbar config endpoint failed")
        return jsonify({"status": "error", "message": "config read/save failed"}), 500


@redbar_put_bp.route("/api/trades", methods=["GET"])
def trades():
    """Recent signal rows (traded, paper and skipped), newest first;
    ``?date=YYYY-MM-DD`` for one day."""
    if not (_authed() or _session_ok()):
        return _unauthorized()
    try:
        from database.redbar_put_db import recent_trades, trade_to_dict, trades_for_date

        day = request.args.get("date")
        if day:
            rows = trades_for_date(day)
        else:
            limit = max(1, min(int(request.args.get("limit", 50)), 200))
            rows = recent_trades(limit)
        return jsonify({"status": "success", "data": [trade_to_dict(r) for r in rows]})
    except Exception:
        logger.exception("redbar trades endpoint failed")
        return jsonify({"status": "error", "message": "trades read failed"}), 500


@redbar_put_bp.route("/api/days", methods=["GET"])
def days():
    """The per-day verdicts (red share, NIFTY regime, why a day did not trade)."""
    if not (_authed() or _session_ok()):
        return _unauthorized()
    try:
        from database.redbar_put_db import day_to_dict, recent_days

        limit = max(1, min(int(request.args.get("limit", 30)), 120))
        return jsonify({"status": "success", "data": [day_to_dict(d) for d in recent_days(limit)]})
    except Exception:
        logger.exception("redbar days endpoint failed")
        return jsonify({"status": "error", "message": "days read failed"}), 500


@redbar_put_bp.route("/api/pnl_curve", methods=["GET"])
def pnl_curve():
    """Intra-hold gross P&L of one day's real trades (``?date=``, default the
    latest traded day) plus the traded dates to pick from."""
    if not (_authed() or _session_ok()):
        return _unauthorized()
    try:
        from database.redbar_put_db import traded_dates
        from services.redbar_curve import build_curve

        dates = traded_dates()
        day = request.args.get("date") or (dates[0] if dates else None)
        if day is not None and day not in dates:
            return jsonify({"status": "error", "message": "no trades on that date"}), 404
        curve = build_curve(day) if day else None
        return jsonify({"status": "success", "data": {"dates": dates, "curve": curve}})
    except Exception:
        logger.exception("redbar pnl_curve endpoint failed")
        return jsonify({"status": "error", "message": "curve build failed"}), 500


@redbar_put_bp.route("/api/pause", methods=["POST"])
def pause():
    """Hold new entries (durable runtime override). Exits still run."""
    if not _authed():
        return _unauthorized()
    svc, err = _service_or_503()
    if err:
        return err
    return jsonify(svc.pause())


@redbar_put_bp.route("/api/resume", methods=["POST"])
def resume():
    if not _authed():
        return _unauthorized()
    svc, err = _service_or_503()
    if err:
        return err
    return jsonify(svc.resume())
