"""Capability report safe for public CI logs; never emits API response data."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from .transport import ApiError, TransportError

def probe(call):
    try:
        return "available", call()
    except ApiError as exc:
        # Only numeric HTTP status; never use response text.
        if exc.status in (401, 403):
            return f"denied_http_{exc.status}", None
        return f"http_{exc.status}", None
    except (TransportError, ValueError):
        return "transport_or_schema_error", None

def diagnose(client, *, today=None):
    report = dict.fromkeys(("authentication", "profile", "listings", "statistics"), "not_tested")
    report["authentication"], _ = probe(client.authenticate)
    if report["authentication"] != "available":
        return report
    report["profile"], profile = probe(client.profile)
    report["listings"], listings = probe(client.listings)
    if profile is None or listings is None:
        return report
    ids = list(dict.fromkeys(
        item["id"] for item in listings["resources"]
        if isinstance(item, dict) and type(item.get("id")) is int and item["id"] > 0
    ))[:25]
    if not ids:
        report["statistics"] = "not_tested_no_items"
        return report
    today = today or datetime.now(ZoneInfo("Europe/Moscow")).date()
    report["statistics"], _ = probe(lambda: client.statistics(ids, today-timedelta(days=7), today-timedelta(days=1)))
    return report
