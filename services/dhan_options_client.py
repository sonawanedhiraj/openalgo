"""Dhan expired-options HTTP client (issue #796, phase 2 of #794).

Talks to ``POST https://api.dhan.co/v2/charts/rollingoption`` only. It does
NOT reuse ``broker/dhan/api/data.get_api_response``: that helper reads the
client id from ``BROKER_API_KEY``, which on this install is the Zerodha key.

Facts it is built on (live probe 2026-12-18, see
``docs/design/dhan_options_history_plan.md``):

* the access token in ``DHAN_BROKER_API_KEY`` is a JWT that lasts 24 h, and
  ``access-token`` is the only auth header the endpoint needs;
* one call covers at most 2 calendar days (wider spans return ``DH-905``);
* Data APIs allow 5 req/s and 100,000 calls/day.

Failures are classified so the backfill can tell "stop the whole run"
(token, subscription, daily cap) apart from "log this window as an error and
move on" (a bad request for one window) and "retry" (rate limit, 5xx, network).
The token is never logged or put into an exception message.
"""

from __future__ import annotations

import base64
import json
import os
import threading
import time
from datetime import date, datetime, timedelta
from typing import Any, Callable

import httpx

from utils.logging import get_logger

logger = get_logger(__name__)

ROLLING_URL = "https://api.dhan.co/v2/charts/rollingoption"
REQUIRED_DATA = ["open", "high", "low", "close", "iv", "volume", "strike", "oi", "spot"]

# Error codes, as strings. Dhan uses both bare numbers ("807") and "DH-9xx".
AUTH_CODES = {"807", "808", "809", "810", "DH-901"}
SUBSCRIPTION_CODES = {"806", "DH-902"}
RATE_CODES = {"805", "DH-904"}

DEFAULT_RATE_PER_SEC = 4.0  # under Dhan's 5/s
DEFAULT_DAILY_CAP = 90_000  # under Dhan's 100,000/day
MAX_RETRIES = 3
TOKEN_REFRESH_MARGIN = timedelta(minutes=5)


class DhanClientError(Exception):
    """Base class. ``code`` is Dhan's error code when there is one."""

    def __init__(self, message: str, code: str | None = None, status: int | None = None):
        super().__init__(message)
        self.code = code
        self.status = status


class DhanAuthError(DhanClientError):
    """Token missing, malformed, expired or rejected. Stops the run."""


class DhanSubscriptionError(DhanClientError):
    """Data API subscription not active. Stops the run."""


class DailyCapReached(DhanClientError):
    """This client's daily call budget is spent. Stops the run."""


class DhanRequestError(DhanClientError):
    """Dhan refused THIS request (bad params, DH-905...). Log the window, continue."""


class DhanTransientError(DhanClientError):
    """Retries exhausted on 429 / 5xx / network errors."""


def decode_token_claims(token: str) -> dict:
    """Decode a JWT's payload WITHOUT verifying it (we only read exp/client id)."""
    try:
        payload = token.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        return json.loads(base64.urlsafe_b64decode(payload))
    except Exception as exc:  # noqa: BLE001 - any parse failure means "not a JWT"
        raise DhanAuthError("DHAN_BROKER_API_KEY is not a Dhan JWT access token") from exc


def _error_code(body: Any) -> tuple[str | None, str]:
    """Pull (code, message) out of either Dhan error shape."""
    if not isinstance(body, dict):
        return None, str(body)[:200]
    code = body.get("errorCode")
    msg = body.get("errorMessage") or ""
    remarks = body.get("remarks")
    if code is None and isinstance(remarks, dict):
        code = remarks.get("error_code")
        msg = remarks.get("error_message") or msg
    if code is None and "data" in body and isinstance(body["data"], dict):
        # some data errors come back as {"data": {"807": "msg"}}
        keys = [k for k in body["data"] if str(k).isdigit()]
        if keys:
            code, msg = keys[0], str(body["data"][keys[0]])
    return (str(code) if code is not None else None), str(msg)[:200]


class _RateLimiter:
    """Minimum spacing between calls (a simple, thread-safe token bucket of 1)."""

    def __init__(
        self, rate_per_sec: float, clock: Callable[[], float], sleep: Callable[[float], None]
    ):
        self.interval = 1.0 / rate_per_sec
        self.clock = clock
        self.sleep = sleep
        self._next = 0.0
        self._lock = threading.Lock()

    def wait(self) -> None:
        with self._lock:
            now = self.clock()
            if now < self._next:
                self.sleep(self._next - now)
                now = self._next
            self._next = now + self.interval


class DhanOptionsClient:
    def __init__(
        self,
        token: str | None = None,
        *,
        rate_per_sec: float = DEFAULT_RATE_PER_SEC,
        daily_cap: int = DEFAULT_DAILY_CAP,
        calls_already_today: int = 0,
        http: httpx.Client | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        now: Callable[[], datetime] = datetime.now,
        token_provider: Callable[[str | None], str] | None = None,
    ):
        """``token_provider(rejected)`` returns a valid token other than ``rejected``.

        With one, a token that is about to expire or is refused is replaced
        mid-run instead of stopping the run.
        """
        token = (token if token is not None else os.getenv("DHAN_BROKER_API_KEY", "")).strip()
        if not token:
            raise DhanAuthError("DHAN_BROKER_API_KEY is not set")
        self._token_provider = token_provider
        self._set_token(token)
        self.daily_cap = int(daily_cap)
        self.calls_made = int(calls_already_today)
        self._http = http or httpx.Client(timeout=30)
        self._limiter = _RateLimiter(rate_per_sec, clock, sleep)
        self._sleep = sleep
        self._now = now

    def _set_token(self, token: str) -> None:
        claims = decode_token_claims(token)
        self._token = token
        self.client_id = str(claims.get("dhanClientId", ""))
        self.expires_at = datetime.fromtimestamp(claims["exp"]) if "exp" in claims else None

    def _refresh_token(self) -> bool:
        """Swap in a fresh token. False without a provider; login failures raise."""
        if self._token_provider is None:
            return False
        self._set_token(self._token_provider(self._token))
        logger.info(f"Dhan token refreshed, valid until {self.expires_at}")
        return True

    def __repr__(self) -> str:  # never show the token
        return f"DhanOptionsClient(client_id={self.client_id!r}, expires_at={self.expires_at})"

    def check_token(self, min_remaining: timedelta = timedelta(minutes=10)) -> None:
        """Raise ``DhanAuthError`` if the token is expired or about to be."""
        if self.expires_at is None:
            return
        left = self.expires_at - self._now()
        if left < min_remaining:
            raise DhanAuthError(
                f"Dhan access token expires at {self.expires_at:%Y-%m-%d %H:%M} "
                f"({'expired' if left.total_seconds() <= 0 else 'too soon'}); "
                "set up Dhan TOTP on the Accounts page, or paste a fresh token into "
                "DHAN_BROKER_API_KEY"
            )

    def fetch_rolling(
        self,
        *,
        security_id: str,
        exchange_segment: str,
        instrument: str,
        expiry_flag: str,
        expiry_code: int,
        strike: str,
        option_type: str,
        interval: str,
        from_date: date,
        to_date: date,
    ) -> dict:
        """One API call (with retries). Returns the parsed JSON body on HTTP 200."""
        if (to_date - from_date).days > 1 or to_date < from_date:
            raise ValueError("Dhan rollingoption accepts at most 2 calendar days per call")
        body = {
            "exchangeSegment": exchange_segment,
            "interval": str(interval),
            "securityId": str(security_id),
            "instrument": instrument,
            "expiryFlag": expiry_flag,
            "expiryCode": int(expiry_code),
            "strike": strike,
            "drvOptionType": {"CE": "CALL", "PE": "PUT"}[option_type],
            "requiredData": REQUIRED_DATA,
            "fromDate": from_date.isoformat(),
            "toDate": to_date.isoformat(),
        }
        if self.expires_at and self.expires_at - self._now() < TOKEN_REFRESH_MARGIN:
            self._refresh_token()
        headers = {
            "access-token": self._token,
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        refreshed = False
        last_err: DhanClientError | None = None
        for attempt in range(MAX_RETRIES + 1):
            if self.calls_made >= self.daily_cap:
                raise DailyCapReached(f"daily call cap {self.daily_cap} reached")
            self._limiter.wait()
            self.calls_made += 1
            try:
                resp = self._http.post(ROLLING_URL, json=body, headers=headers)
            except httpx.HTTPError as exc:
                last_err = DhanTransientError(f"network error: {type(exc).__name__}")
                self._backoff(attempt)
                continue
            try:
                parsed = resp.json()
            except ValueError:
                parsed = {"errorMessage": resp.text[:200]}
            if resp.status_code == 200 and isinstance(parsed, dict) and "data" in parsed:
                return parsed
            code, msg = _error_code(parsed)
            if code in AUTH_CODES or resp.status_code == 401:
                if not refreshed and attempt < MAX_RETRIES and self._refresh_token():
                    refreshed = True  # once per call: a second refusal stops the run
                    headers["access-token"] = self._token
                    continue
                raise DhanAuthError(
                    f"Dhan rejected the token ({code}: {msg})", code, resp.status_code
                )
            if code in SUBSCRIPTION_CODES:
                raise DhanSubscriptionError(
                    f"Dhan Data API not subscribed ({code}: {msg})", code, resp.status_code
                )
            if code in RATE_CODES or resp.status_code == 429 or resp.status_code >= 500:
                last_err = DhanTransientError(
                    f"HTTP {resp.status_code} {code or ''} {msg}".strip(), code, resp.status_code
                )
                self._backoff(attempt)
                continue
            raise DhanRequestError(f"HTTP {resp.status_code} {code}: {msg}", code, resp.status_code)
        if last_err is None:  # unreachable: the loop always sets it before falling through
            raise DhanTransientError("retries exhausted")
        raise last_err

    def _backoff(self, attempt: int) -> None:
        if attempt < MAX_RETRIES:
            self._sleep(min(30.0, 2.0 * (2**attempt)))
