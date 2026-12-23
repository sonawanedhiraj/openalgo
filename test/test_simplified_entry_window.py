import datetime as dt
import threading
from unittest.mock import Mock, patch

import pytest

from services import simplified_stock_engine_service as service


@pytest.mark.parametrize(
    "hour,minute,mode,flag,blocked",
    [
        (5, 29, "sandbox", "true", False),
        (5, 30, "sandbox", "true", True),
        (6, 29, "sandbox", "true", True),
        (6, 30, "sandbox", "true", False),
        (6, 0, "sandbox", None, False),
        (6, 0, "sandbox", "false", False),
        (6, 0, "live", "true", False),
        (6, 0, "disabled", "true", False),
    ],
)
def test_entry_window(monkeypatch, hour, minute, mode, flag, blocked):
    key = "SIMPLIFIED_SANDBOX_SKIP_11_IST"
    if flag is None:
        monkeypatch.delenv(key, raising=False)
    else:
        monkeypatch.setenv(key, flag)
    instant = dt.datetime(2026, 1, 5, hour, minute, tzinfo=dt.UTC)
    svc = Mock(_lock=threading.Lock())
    svc._apply_persistent_mode.side_effect = lambda: setattr(svc, "mode", mode)
    svc._entry_held_by_override.return_value = False
    # Stop at the next risk check to avoid order submission or database access.
    with (
        patch(
            "services.risk_service.daily_circuit_breaker_tripped", return_value=(True, "test")
        ) as risk,
        patch.object(service.dt, "datetime") as clock,
    ):
        clock.now.side_effect = lambda tz: instant.astimezone(tz)
        service.SimplifiedStockEngineService._place_entry_order(svc, Mock(symbol="ABC"), "", "")
    assert risk.call_count == int(not blocked)
    svc.engine.clear_pending_entry.assert_called_once_with("ABC")
