"""Dhan data-API token: generate it from client id + PIN + TOTP (issue #804).

Dhan access tokens last 24 h. ``POST https://auth.dhan.co/app/generateAccessToken``
returns a fresh one for a client id, PIN and TOTP code, so unlike Zerodha this
needs no browser. The PIN and TOTP secret are the ones saved on ``/accounts``
(encrypted, ``broker='dhan'`` in ``broker_login_credentials`` and
``broker_totp_secrets``).

``/RenewToken`` is deliberately not used: Dhan documents it only for tokens
generated on Dhan Web that are still active.

This is for DATA calls only. It never touches the broker session in ``auth``.

Rules:

* Dhan takes the PIN and TOTP in the query string, so the request goes through
  ``http.client``, which does not log URLs. httpx, requests and urllib3 can.
* A failed login is raised, never retried: repeated wrong PINs can lock the
  account.
"""

from __future__ import annotations

import http.client
import json
import os
import threading
import time
from datetime import datetime, timedelta
from urllib.parse import urlencode

import pyotp

from services.dhan_options_client import DhanAuthError, decode_token_claims
from utils.logging import get_logger

logger = get_logger(__name__)

BROKER = "dhan"
AUTH_HOST = "auth.dhan.co"
AUTH_PATH = "/app/generateAccessToken"
MIN_REMAINING = timedelta(minutes=10)

_lock = threading.Lock()


def init_tables() -> None:
    """Create the three tables. The CLI can run before the app ever booted this code."""
    from database import broker_login_credentials_db, broker_totp_db, dhan_token_db

    broker_login_credentials_db.init_db()
    broker_totp_db.init_db()
    dhan_token_db.init_db()


def token_expiry(token: str | None) -> datetime | None:
    """Local expiry time from the JWT, or None when it can't be read."""
    if not token:
        return None
    try:
        return datetime.fromtimestamp(decode_token_claims(token)["exp"])
    except (DhanAuthError, KeyError, TypeError, ValueError, OSError):
        return None


def is_configured() -> bool:
    from database import broker_login_credentials_db, broker_totp_db

    return broker_login_credentials_db.has_credentials(BROKER) and broker_totp_db.has_secret(BROKER)


def _post(params: dict) -> tuple[int, str]:
    conn = http.client.HTTPSConnection(AUTH_HOST, timeout=30)
    try:
        conn.request(
            "POST",
            f"{AUTH_PATH}?{urlencode(params)}",
            headers={"Accept": "application/json", "Content-Length": "0"},
        )
        resp = conn.getresponse()
        return resp.status, resp.read().decode("utf-8", "replace")
    finally:
        conn.close()


def _error_message(body: object) -> str:
    if isinstance(body, dict):
        for key in ("errorMessage", "message", "remarks", "error"):
            if isinstance(body.get(key), str) and body[key]:
                return body[key][:200]
    return "no access token in the response"


def generate_token() -> str:
    """Log in with the stored PIN + TOTP once, store the token and return it."""
    from database import broker_login_credentials_db, broker_totp_db, dhan_token_db

    creds = broker_login_credentials_db.get_credentials(BROKER)
    secret = broker_totp_db.get_secret(BROKER)
    if not creds or not secret:
        raise DhanAuthError("Dhan client ID, PIN and TOTP key are not set up (Accounts page)")
    client_id, pin = creds

    totp = pyotp.TOTP(secret)
    left = totp.interval - time.time() % totp.interval
    if left < 3:  # the code would expire in flight
        time.sleep(left + 0.5)

    failure = None
    try:
        status, raw = _post({"dhanClientId": client_id, "pin": pin, "totp": totp.now()})
    except (OSError, http.client.HTTPException) as exc:
        failure = f"Dhan login failed: network error ({type(exc).__name__})"
    if failure:  # raised outside the except so the request URL is not chained in
        raise DhanAuthError(failure)

    try:
        body = json.loads(raw)
    except ValueError:
        body = None
    token = body.get("accessToken") if isinstance(body, dict) else None
    if status != 200 or not token:
        message = _error_message(body).replace(pin, "***")
        raise DhanAuthError(f"Dhan login failed (HTTP {status}): {message}", status=status)

    if not dhan_token_db.save_token(token):
        logger.error("Dhan token generated but not stored; it is used for this process only")
    logger.info(f"Dhan data token generated, valid until {token_expiry(token)}")
    return token


def get_access_token(rejected: str | None = None) -> str:
    """A usable token: the longest-lived of the stored and ``.env`` ones, else a new one.

    ``rejected`` is a token Dhan just refused. It is never handed back, but a
    newer stored one (another process may have generated it) is.
    """
    from database import dhan_token_db

    with _lock:
        cutoff = datetime.now() + MIN_REMAINING
        valid = []
        for token in (dhan_token_db.get_token(), os.getenv("DHAN_BROKER_API_KEY", "").strip()):
            expiry = token_expiry(token)
            if token and token != rejected and expiry and expiry > cutoff:
                valid.append((expiry, token))
        if valid:
            return max(valid)[1]
        return generate_token()
