"""Transactional durable inbox, accepted journal, quarantine, read models.

SQLite is the zero-dependency reference implementation, not a distributed
broker. All processing effects and inbox acknowledgement share one transaction.
"""
from __future__ import annotations
from contextlib import contextmanager
from pathlib import Path
import json
import sqlite3
import time
from .contracts import ContractError, canonical, utc_now, validate

SCHEMA = """
CREATE TABLE IF NOT EXISTS inbox(
 id INTEGER PRIMARY KEY AUTOINCREMENT, raw TEXT NOT NULL,
 received_at TEXT NOT NULL, outcome TEXT NOT NULL DEFAULT 'pending',
 detail TEXT NOT NULL DEFAULT '', finished_at TEXT,
 latency_ms INTEGER, repaired_from INTEGER REFERENCES inbox(id)
);
CREATE INDEX IF NOT EXISTS inbox_pending ON inbox(outcome, id);
CREATE TABLE IF NOT EXISTS journal(
 row_id INTEGER PRIMARY KEY REFERENCES inbox(id),
 event_id TEXT NOT NULL UNIQUE,
 tenant TEXT NOT NULL, kind TEXT NOT NULL, entity TEXT NOT NULL,
 seq INTEGER NOT NULL, occurred_at TEXT NOT NULL, correlation TEXT NOT NULL,
 raw TEXT NOT NULL, payload TEXT NOT NULL,
 UNIQUE(tenant, kind, entity, seq)
);
CREATE TABLE IF NOT EXISTS orders(
 tenant TEXT NOT NULL, entity TEXT NOT NULL, seq INTEGER NOT NULL,
 store TEXT NOT NULL, status TEXT NOT NULL, amount_minor INTEGER NOT NULL,
 payload TEXT NOT NULL, event_id TEXT NOT NULL, occurred_at TEXT NOT NULL,
 PRIMARY KEY(tenant, entity)
);
CREATE TABLE IF NOT EXISTS inventory(
 tenant TEXT NOT NULL, entity TEXT NOT NULL, seq INTEGER NOT NULL,
 store TEXT NOT NULL, sku TEXT NOT NULL, on_hand INTEGER NOT NULL,
 event_id TEXT NOT NULL, occurred_at TEXT NOT NULL,
 PRIMARY KEY(tenant, entity)
);
CREATE TABLE IF NOT EXISTS control(key TEXT PRIMARY KEY, value TEXT NOT NULL);
INSERT OR IGNORE INTO control VALUES ('paused', '0'), ('replay_count', '0');
"""


class EventStore:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connection() as c:
            c.execute("PRAGMA journal_mode=WAL")
            c.executescript(SCHEMA)

    @contextmanager
    def connection(self):
        c = sqlite3.connect(self.path, timeout=15, isolation_level=None)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys=ON")
        try:
            yield c
        finally:
            c.close()

    @contextmanager
    def transaction(self):
        with self.connection() as c:
            c.execute("BEGIN IMMEDIATE")
            try:
                yield c
                c.commit()
            except BaseException:
                c.rollback()
                raise

    def submit(self, events: list[object], repaired_from: int | None = None) -> list[int]:
        if not 1 <= len(events) <= 500:
            raise ValueError("Submit 1–500 events per batch")
        raw_events = [canonical(event) for event in events]
        if any(len(raw) > 64_000 for raw in raw_events):
            raise ValueError("Each event must be <=64 KB")
        with self.transaction() as c:
            if repaired_from is not None:
                row = c.execute("SELECT outcome FROM inbox WHERE id=?", (repaired_from,)).fetchone()
                if row is None or row["outcome"] != "quarantined" or len(events) != 1:
                    raise ValueError("Repair requires one quarantined inbox row")
            return [c.execute(
                "INSERT INTO inbox(raw,received_at,repaired_from) VALUES (?,?,?)",
                (raw, utc_now(), repaired_from)).lastrowid for raw in raw_events]

    @staticmethod
    def _project(c, e: dict):
        p = e["payload"]
        if e["event_type"] == "order.snapshot":
            c.execute("""
                INSERT INTO orders VALUES (?,?,?,?,?,?,?,?,?)
                ON CONFLICT(tenant,entity) DO UPDATE SET
                seq=excluded.seq,store=excluded.store,status=excluded.status,
                amount_minor=excluded.amount_minor,payload=excluded.payload,
                event_id=excluded.event_id,occurred_at=excluded.occurred_at
                WHERE excluded.seq > orders.seq
            """, (e["tenant_id"], e["entity_id"], e["sequence"], p["store_id"], p["status"],
                  p["amount_minor"], canonical(p), e["event_id"], e["occurred_at"]))
        else:
            c.execute("""
                INSERT INTO inventory VALUES (?,?,?,?,?,?,?,?)
                ON CONFLICT(tenant,entity) DO UPDATE SET
                seq=excluded.seq,store=excluded.store,sku=excluded.sku,on_hand=excluded.on_hand,
                event_id=excluded.event_id,occurred_at=excluded.occurred_at
                WHERE excluded.seq > inventory.seq
            """, (e["tenant_id"], e["entity_id"], e["sequence"], p["store_id"], p["sku"],
                  p["on_hand"], e["event_id"], e["occurred_at"]))

    def _apply(self, c, row) -> tuple[str, str]:
        try:
            e = validate(json.loads(row["raw"]))
        except (ContractError, ValueError, TypeError) as exc:
            return "quarantined", str(exc)
        previous = c.execute("SELECT raw FROM journal WHERE event_id=?", (e["event_id"],)).fetchone()
        if previous:
            return ("duplicate", "same event_id and content") if previous["raw"] == row["raw"] else (
                "quarantined", "event_id collision: previously accepted content differs")
        key = (e["tenant_id"], e["event_type"], e["entity_id"], e["sequence"])
        previous = c.execute("SELECT payload FROM journal WHERE tenant=? AND kind=? AND entity=? AND seq=?", key).fetchone()
        if previous:
            return ("duplicate", "same entity version and snapshot") if previous["payload"] == canonical(e["payload"]) else (
                "quarantined", "entity sequence collision: conflicting snapshot")
        c.execute("""
            INSERT INTO journal VALUES (?,?,?,?,?,?,?,?,?,?)
        """, (row["id"], e["event_id"], *key, e["occurred_at"], e["correlation_id"],
              row["raw"], canonical(e["payload"])))
        self._project(c, e)
        return "accepted", "journal persisted; projection updated if newest"

    def process_batch(self, limit: int = 100) -> int:
        with self.transaction() as c:
            if c.execute("SELECT value FROM control WHERE key='paused'").fetchone()[0] == "1":
                return 0
            rows = c.execute("SELECT * FROM inbox WHERE outcome='pending' ORDER BY id LIMIT ?", (limit,)).fetchall()
            for row in rows:
                outcome, detail = self._apply(c, row)
                from datetime import datetime
                elapsed = max(0, round((datetime.fromisoformat(utc_now().replace("Z", "+00:00")) -
                                       datetime.fromisoformat(row["received_at"].replace("Z", "+00:00"))).total_seconds() * 1000))
                c.execute("UPDATE inbox SET outcome=?, detail=?, finished_at=?, latency_ms=? WHERE id=?",
                          (outcome, detail, utc_now(), elapsed, row["id"]))
            return len(rows)

    def pause(self, paused: bool):
        with self.transaction() as c:
            c.execute("UPDATE control SET value=? WHERE key='paused'", ("1" if paused else "0",))

    def replay(self) -> dict:
        start = time.monotonic()
        with self.transaction() as c:
            count = c.execute("SELECT COUNT(*) FROM journal").fetchone()[0]
            c.execute("DELETE FROM orders")
            c.execute("DELETE FROM inventory")
            for row in c.execute("SELECT raw FROM journal ORDER BY row_id"):
                self._project(c, json.loads(row["raw"]))
            c.execute("UPDATE control SET value=CAST(value AS INTEGER)+1 WHERE key='replay_count'")
        return {"replayed": count, "elapsed_ms": round((time.monotonic()-start)*1000, 2)}

    def recent_accepted(self, kind: str = "order.snapshot") -> dict | None:
        with self.connection() as c:
            row = c.execute("SELECT raw FROM journal WHERE kind=? ORDER BY row_id DESC LIMIT 1", (kind,)).fetchone()
            return json.loads(row["raw"]) if row else None

    def dashboard(self) -> dict:
        with self.connection() as c:
            # One consistent read without blocking the writer under WAL.
            c.execute("BEGIN")
            counts = {row["outcome"]: row["n"] for row in c.execute(
                "SELECT outcome,COUNT(*) AS n FROM inbox GROUP BY outcome")}
            counts = {key: counts.get(key, 0) for key in ("pending", "accepted", "duplicate", "quarantined")}
            config = dict(c.execute("SELECT key,value FROM control"))
            order_rows = [dict(row) for row in c.execute("SELECT * FROM orders ORDER BY tenant,entity")]
            inventory = [dict(row) for row in c.execute("SELECT * FROM inventory ORDER BY tenant,store,sku")]
            stores = {}
            reserved = {}
            for row in order_rows:
                p = json.loads(row["payload"])
                entry = stores.setdefault((row["tenant"], row["store"]), {"tenant": row["tenant"], "store": row["store"],
                  "orders": 0, "fulfilled_minor": 0, "open_orders": 0, "cancelled": 0})
                entry["orders"] += 1
                if row["status"] == "fulfilled":
                    entry["fulfilled_minor"] += row["amount_minor"]
                elif row["status"] == "cancelled":
                    entry["cancelled"] += 1
                else:
                    entry["open_orders"] += 1
                    for item in p["items"]:
                        key = (row["tenant"], row["store"], item["sku"])
                        reserved[key] = reserved.get(key, 0) + item["quantity"]
            for row in inventory:
                row["reserved"] = reserved.get((row["tenant"], row["store"], row["sku"]), 0)
                row["available"] = row["on_hand"] - row["reserved"]
            recent = [dict(row) for row in c.execute(
                "SELECT id,raw,received_at,outcome,detail,finished_at,latency_ms,repaired_from FROM inbox ORDER BY id DESC LIMIT 40")]
            for row in recent:
                raw = json.loads(row.pop("raw"))
                # Unvalidated payloads can be scalar; present metadata defensively.
                if isinstance(raw, dict):
                    row.update({k: raw.get(k) for k in ("event_id","tenant_id","event_type","entity_id","sequence","correlation_id")})
                row["event"] = raw
            latency = [row[0] for row in c.execute("SELECT latency_ms FROM inbox WHERE latency_ms IS NOT NULL ORDER BY latency_ms")]
            p95 = latency[max(0, (95*len(latency)+99)//100-1)] if latency else 0
            c.commit()
            return {"counts": counts, "paused": config["paused"] == "1", "replay_count": int(config["replay_count"]),
                    "orders": len(order_rows), "fulfilled_minor": sum(e["fulfilled_minor"] for e in stores.values()),
                    "open_orders": sum(e["open_orders"] for e in stores.values()), "stores": list(stores.values()),
                    "inventory": inventory, "p95_latency_ms": p95, "recent": recent}
