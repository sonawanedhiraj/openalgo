"""Authenticated OpenAlgo adapter. No broker calls from the standalone host."""

import math

NAME = "r136"


def effective():
    from services.mode_service import resolve_order_mode

    return resolve_order_mode(NAME).value


def require_live():
    if effective() != "live":
        raise ValueError("Live routing unavailable. Check Analyze and broker positions.")


def blocked():
    from database.strategy_runtime_override_db import is_entry_blocked

    return is_entry_blocked(NAME)[0]


class Broker:
    def key(self):
        from database.auth_db import get_first_available_api_key

        key = get_first_available_api_key()
        if not key:
            raise ValueError("Broker credentials unavailable")
        return key

    def position(self, symbol):
        from services.positionbook_service import get_positionbook

        require_live()
        ok, response, _ = get_positionbook(api_key=self.key(), mode_key=NAME)
        if (
            not ok
            or not isinstance(response.get("data"), list)
            or response.get("mode") == "analyze"
        ):
            raise ValueError("Cannot confirm live position")
        return sum(
            int(row["quantity"])
            for row in response["data"]
            if row["symbol"] == symbol and row["exchange"] == "NSE" and row["product"] == "MIS"
        )

    def submit(self, p):
        from services.place_order_service import place_order

        key = self.key()
        require_live()
        if p["entry"] and blocked():
            raise ValueError("Entry blocked")
        order = {
            "apikey": key,
            "strategy": NAME,
            "exchange": "NSE",
            "product": "MIS",
            "pricetype": "MARKET",
            "symbol": p["symbol"],
            "action": p["action"],
            "quantity": str(p["qty"]),
        }
        ok, response, _ = place_order(order, api_key=key, mode_key=NAME)
        if not ok or response.get("mode") == "analyze" or not response.get("orderid"):
            raise ValueError("Order acknowledgement uncertain. Verify at broker.")
        return str(response["orderid"])

    def result(self, p):
        from services.orderstatus_service import get_order_status
        from services.tradebook_service import get_tradebook

        require_live()
        key = self.key()
        ok, response, _ = get_order_status({"strategy": NAME, "orderid": p["id"]}, api_key=key)
        if not ok or response.get("mode") == "analyze":
            return None
        row = response["data"]
        status = str(row["order_status"]).lower()
        if status not in ("complete", "filled", "traded", "cancelled", "canceled", "rejected"):
            return None
        if (
            str(row["orderid"]) != p["id"]
            or row["symbol"] != p["symbol"]
            or row["action"].upper() != p["action"]
        ):
            raise ValueError("Order identity mismatch")
        ok, response, _ = get_tradebook(api_key=key)
        if not ok or response.get("mode") == "analyze":
            return None
        trades = [t for t in response["data"] if str(t["orderid"]) == p["id"]]
        qty = 0
        value = 0
        for t in trades:
            if (
                t["symbol"] != p["symbol"]
                or t["action"].upper() != p["action"]
                or t["product"] != "MIS"
                or t["exchange"] != "NSE"
            ):
                raise ValueError("Trade identity mismatch")
            price = float(t["average_price"])
            count = int(t["quantity"])
            if not math.isfinite(price) or price <= 0 or count <= 0:
                raise ValueError("Invalid trade")
            qty += count
            value += count * price
        if qty > p["qty"]:
            raise ValueError("Excess fill")
        if status in ("complete", "traded", "filled") and qty != p["qty"]:
            return None
        return qty, value
