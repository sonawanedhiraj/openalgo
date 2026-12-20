"""Dhan data-token setup API (``/api/dhan-token``, issue #804).

Saves the client id, PIN and TOTP key used to generate the Dhan data-API token,
and generates one on demand. Write-only: the PIN, TOTP key and token are never
returned. Gated on ``"user" in session``, never ``check_session_validity``,
whose failure path revokes broker tokens (issue #462).
"""

import re
from functools import wraps

import pyotp
from flask import Blueprint, jsonify, request, session

from database import broker_login_credentials_db as creds_db
from database import broker_totp_db as totp_db
from database import dhan_token_db
from services import dhan_token_service as svc
from services.dhan_options_client import DhanAuthError
from utils.logging import get_logger

logger = get_logger(__name__)

dhan_data_token_bp = Blueprint("dhan_data_token_bp", __name__, url_prefix="/api/dhan-token")


def require_login(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if "user" not in session:
            return jsonify({"status": "error", "message": "Login required."}), 401
        return f(*args, **kwargs)

    return decorated_function


def _error(message: str, code: int):
    return jsonify({"status": "error", "message": message}), code


def _status() -> dict:
    expiry = svc.token_expiry(dhan_token_db.get_token())
    return {
        "status": "success",
        "configured": svc.is_configured(),
        "client_id": creds_db.get_user_id(svc.BROKER),
        "expires_at": expiry.astimezone().isoformat() if expiry else None,
    }


@dhan_data_token_bp.route("", methods=["GET"])
@require_login
def status():
    return jsonify(_status())


@dhan_data_token_bp.route("", methods=["POST"])
@require_login
def save():
    data = request.get_json(silent=True) or {}
    client_id = str(data.get("client_id") or "").strip()
    pin = str(data.get("pin") or "").strip()
    secret = re.sub(r"[\s-]", "", str(data.get("totp_secret") or "")).upper()

    if not re.fullmatch(r"\d{6,15}", client_id):
        return _error("Client ID must be the numeric Dhan client ID.", 400)
    if not re.fullmatch(r"\d{4,8}", pin):
        return _error("PIN must be 4 to 8 digits.", 400)
    try:
        if len(secret) < 16:
            raise ValueError("too short")
        pyotp.TOTP(secret).now()
    except Exception:
        return _error("Invalid TOTP key. Paste the setup key from Dhan, not the 6-digit code.", 400)

    if not (
        creds_db.set_credentials(svc.BROKER, client_id, pin)
        and totp_db.set_secret(svc.BROKER, secret)
    ):
        return _error("Failed to store the Dhan login.", 500)
    dhan_token_db.delete_token()  # it may belong to the previous client id
    return jsonify(_status())


@dhan_data_token_bp.route("", methods=["DELETE"])
@require_login
def remove():
    creds_db.delete_credentials(svc.BROKER)
    totp_db.delete_secret(svc.BROKER)
    dhan_token_db.delete_token()
    return jsonify(_status())


@dhan_data_token_bp.route("/generate", methods=["POST"])
@require_login
def generate():
    try:
        svc.generate_token()
    except DhanAuthError as exc:
        logger.warning(f"Dhan token generation failed: {exc}")
        return _error(str(exc), 502)
    return jsonify(_status())
