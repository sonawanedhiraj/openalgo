"""Serialize all R136 flips with its durable decision/intent lock."""

from .runner import initial


def selected(root):
    if root.get("route") == "live":
        return root["live"]
    return root


def guard(root, target, change):
    from services.strategy_mode_service import FlipOutcome

    if root.get("current") or root.get("live", {}).get("current"):
        return FlipOutcome(
            False,
            "r136",
            target,
            blockers=[
                "Resolve the current R136 signal, broker orders and exposure before changing mode."
            ],
        )
    outcome = change()
    if outcome.accepted and root.get("route", "sandbox") != target:
        if "live" not in root:
            root["live"] = initial()
        for account in (root, root["live"]):
            account["enabled"] = False
            account["revision"] += 1
            account["status"] = "Review settings and enable entries"
        root["route"] = target
    return outcome


def switch(target, change):
    from flask import current_app, has_app_context

    from services.strategy_mode_service import FlipOutcome

    if not has_app_context() or not current_app.extensions.get("r136_integrated"):
        return FlipOutcome(
            False, "r136", target, blockers=["Use the authenticated OpenAlgo dashboard for R136."]
        )
    results = []
    current_app.extensions["r136"].access(lambda root: results.append(guard(root, target, change)))
    return results[0]
