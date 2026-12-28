"""Synthetic scenario generator. No real customers, payments or external APIs."""
from __future__ import annotations
from copy import deepcopy
import random
import uuid
from .contracts import new_event

PRODUCTS = {"coffee": 24900, "tea": 17900, "granola": 32900, "bottle": 49900}
STORES = {"northstar": ["store-01", "online"], "fieldstone": ["store-02", "online"]}


def scenario(count: int = 40, *, seed: int = 27) -> list[dict]:
    if not 1 <= count <= 150:
        raise ValueError("Use 1–150 orders per scenario")
    rng = random.Random(seed)
    run_id = uuid.uuid4().hex[:10]
    events = []
    for tenant, stores in STORES.items():
        for store in stores:
            for sku in PRODUCTS:
                events.append(new_event(tenant, "inventory.snapshot", f"{store}.{sku}", 1,
                                        {"store_id": store, "sku": sku, "on_hand": rng.randint(35, 95)}))
    for n in range(count):
        tenant = rng.choice(list(STORES))
        store = rng.choice(STORES[tenant])
        sku = rng.choice(list(PRODUCTS))
        quantity = rng.randint(1, 4)
        order_id = f"order-{run_id}-{n+1:03d}"
        correlation = uuid.uuid4().hex
        payload = {"store_id": store, "status": "created", "currency": "INR",
                   "amount_minor": quantity*PRODUCTS[sku],
                   "items": [{"sku": sku, "quantity": quantity, "unit_price_minor": PRODUCTS[sku]}]}
        first = new_event(tenant, "order.snapshot", order_id, 1, payload, correlation)
        status = rng.choices(["fulfilled", "confirmed", "cancelled"], weights=[65, 30, 5])[0]
        second = new_event(tenant, "order.snapshot", order_id, 2, {**payload, "status": status}, correlation)
        events += [first, second] if n % 5 else [second, first]
    # Inventory snapshots use sequence 1 across batches; only create first time
    # when the DB has no inventory. Caller filters them on subsequent runs.
    return events


def duplicate(event: dict) -> dict:
    return deepcopy(event)


def invalid(event: dict) -> dict:
    result = deepcopy(event)
    result["event_id"] = uuid.uuid4().hex
    result["schema_version"] = 99
    return result
