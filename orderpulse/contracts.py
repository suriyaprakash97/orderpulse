"""Versioned event contract. Only synthetic retail facts; no customer PII."""
from __future__ import annotations
from datetime import datetime, timezone
import json
import re
import uuid

IDENT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,95}$")
STATUSES = {"created", "confirmed", "fulfilled", "cancelled"}
MAX_INT = 2_147_483_647


class ContractError(ValueError):
    pass


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def canonical(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)


def ident(value: object, field: str) -> str:
    if not isinstance(value, str) or not IDENT.fullmatch(value):
        raise ContractError(f"{field}: expected an identifier (1–96 characters)")
    return value


def integer(value: object, field: str, low: int = 0, high: int = MAX_INT) -> int:
    if type(value) is not int or not low <= value <= high:
        raise ContractError(f"{field}: expected integer between {low} and {high}")
    return value


def require_keys(obj: dict, fields: set[str], name: str) -> None:
    if set(obj) != fields:
        raise ContractError(f"{name}: missing {sorted(fields - set(obj))}, unexpected {sorted(set(obj) - fields)}")


def validate(event: object) -> dict:
    if not isinstance(event, dict):
        raise ContractError("event: expected an object")
    require_keys(event, {"event_id", "schema_version", "tenant_id", "event_type", "entity_id",
                         "sequence", "occurred_at", "correlation_id", "payload"}, "event")
    for key in ("event_id", "tenant_id", "entity_id", "correlation_id"):
        ident(event[key], key)
    if integer(event["schema_version"], "schema_version", 1, 100) != 1:
        raise ContractError("unsupported schema_version; inspect quarantine before replay")
    integer(event["sequence"], "sequence", 1)
    try:
        occurred = datetime.fromisoformat(event["occurred_at"].replace("Z", "+00:00"))
        if occurred.tzinfo is None:
            raise ValueError()
    except (ValueError, AttributeError, TypeError):
        raise ContractError("occurred_at: expected ISO 8601 timestamp with timezone") from None
    p = event["payload"]
    if not isinstance(p, dict):
        raise ContractError("payload: expected an object")
    if event["event_type"] == "order.snapshot":
        require_keys(p, {"store_id", "status", "currency", "amount_minor", "items"}, "order payload")
        ident(p["store_id"], "store_id")
        if not isinstance(p["status"], str) or p["status"] not in STATUSES:
            raise ContractError("order status is unsupported")
        if p["currency"] != "INR":
            raise ContractError("demo contract supports INR only")
        integer(p["amount_minor"], "amount_minor", 0, 100_000_000)
        if not isinstance(p["items"], list) or not 1 <= len(p["items"]) <= 100:
            raise ContractError("items: expected 1–100 entries")
        seen = set()
        total = 0
        for item in p["items"]:
            if not isinstance(item, dict):
                raise ContractError("item: expected an object")
            require_keys(item, {"sku", "quantity", "unit_price_minor"}, "item")
            sku = ident(item["sku"], "sku")
            if sku in seen:
                raise ContractError("items: duplicated SKU")
            seen.add(sku)
            total += integer(item["quantity"], "quantity", 1, 10_000) * integer(item["unit_price_minor"], "unit_price_minor", 0, 100_000_000)
        if p["amount_minor"] != total:
            raise ContractError("amount_minor does not match item totals")
    elif event["event_type"] == "inventory.snapshot":
        require_keys(p, {"store_id", "sku", "on_hand"}, "inventory payload")
        ident(p["store_id"], "store_id")
        ident(p["sku"], "sku")
        integer(p["on_hand"], "on_hand", 0, 10_000_000)
        if event["entity_id"] != f'{p["store_id"]}.{p["sku"]}':
            raise ContractError("inventory entity_id must be store_id.sku")
    else:
        raise ContractError("unsupported event_type")
    return event


def new_event(tenant_id: str, event_type: str, entity_id: str, sequence: int,
              payload: dict, correlation_id: str | None = None) -> dict:
    return {"event_id": uuid.uuid4().hex, "schema_version": 1, "tenant_id": tenant_id,
            "event_type": event_type, "entity_id": entity_id, "sequence": sequence,
            "occurred_at": utc_now(), "correlation_id": correlation_id or uuid.uuid4().hex,
            "payload": payload}
