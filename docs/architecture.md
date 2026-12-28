# OrderPulse: architecture case study

## Decision brief

A fictional omnichannel retailer needs current sales and stock exposure across stores without corrupting reporting when messages arrive more than once, out of order, or with invalid contracts. This is a synthetic, non-clinical reference project. It contains no client data, proprietary work, account identifiers, secrets, or production telemetry.

### Requirements and explicit boundaries

| Requirement | Proposed production target (not a measured SLA) | Local evidence |
|---|---|---|
| Ingest 60k+ events/day, bursts 5× average | Autoscale independently, provision for actual peak | Synthetic scenario and burst tests |
| Accuracy | No double-counted entity version; integer minor units | At-least-once tests and replay checks |
| Latency | p95 < 5s from ingestion to projection | Measured local inbox latency only |
| Availability | 99.9% service target with zone-aware infrastructure | Pause/restart and durable queue test; not cloud HA |
| Recoverability | RPO/RTO set with business (illustrative <5 min/<60 min) | Replay and failed-transaction recovery |
| Security | Tenant identity from trusted token, scoped roles, network isolation | Tenant keys in database; demo is localhost-only, no real authentication |
| Data quality | Contract versions, quarantine, corrective replay | Malformed and conflicting events isolated |

## Local implementation (working)

```mermaid
flowchart LR
  A[Synthetic point of sale / e-commerce] --> B[HTTP ingestion]
  B --> C[(Durable inbox)]
  C --> D[Transactional worker]
  D -->|invalid| E[(Quarantine)]
  D -->|valid unique| F[(Accepted event journal)]
  F --> G[Latest order and stock projections]
  G --> H[Operations dashboard]
  E -->|manual corrected event| C
  F -->|atomic rebuild| G
```

The minimal runtime uses Python standard library and SQLite with WAL. HTTP 202 means the event was committed to the inbox, not that its business effect was applied. Within one SQLite transaction, the worker validates, writes the journal, updates projections, and acknowledges the inbox. A transaction rollback leaves the event pending. Duplicate event IDs, equivalent aggregate versions, conflicting payloads and invalid schema versions have explicit outcomes. The entity version controls order: a delayed old snapshot can enter the journal but cannot regress the projection.

## Azure mapping (proposed target, not deployed)

```mermaid
flowchart LR
  POS[Stores / APIs] --> APIM[API Management + Entra ID]
  APIM --> FUNC[Azure Functions ingestion]
  FUNC --> EH[Event Hubs]
  EH --> WORK[Azure Functions / container worker]
  WORK --> RAW[Blob Storage raw archive]
  WORK --> PG[Azure Database for PostgreSQL]
  PG --> DASH[Read API + dashboard]
  WORK --> Q[Quarantine store + repair workflow]
  RAW --> REPLAY[Reprocessing job]
  REPLAY --> WORK
  MON[Azure Monitor + App Insights] -. traces/metrics .-> FUNC
  MON -. traces/metrics .-> WORK
  MON -. health .-> PG
```

| Component | Demonstration | Proposed production path |
|---|---|---|
| API | loopback Python HTTP | APIM, authenticated Functions, rate limits |
| Stream | SQLite inbox; optional Event Hubs emulator | Event Hubs partition key tenant/entity |
| Raw | SQLite immutable-by-application journal; optional Azurite archive | Azure Blob Storage with defined retention, immutability policy where needed |
| Processing | SQLite transaction and local worker | Idempotent worker with PostgreSQL unique keys and transaction; durable inbox/outbox |
| Projections | SQLite latest order & stock | Azure PostgreSQL Flexible Server; downstream lakehouse/BI when justified |
| Monitoring | Local event trace, outcome counts, p95 queue latency | OTel/Monitor, structured correlation IDs, retention-controlled logs |
| IaC | Bicep starter for isolated Storage/Event Hubs | Complete landing zone, private endpoints, managed identities, database/Functions, budget governance, reviewed deployment |

Azure emulation does not imply cloud equivalence. Azurite does not emulate all Azure Storage features; Event Hubs emulator does not replicate production identity, networks, quotas, availability or scaling. The starter IaC intentionally has public access and shared-key authentication disabled; it requires VNet/private endpoints and role assignments before a real environment is usable. No deployment action is supplied.

## Data model & invariants

- Event envelope: event_id, schema_version, tenant_id, source entity, per-entity monotonic sequence, time, correlation ID, payload.
- Order snapshots carry full current order state and line prices; all amounts are integer paise in INR. Aggregate uniqueness: (tenant_id, event_type, entity_id, sequence).
- Inventory snapshots are on-hand facts from a separate source. Open orders are reservations; fulfilled sales do **not** implicitly decrement stock. Production warehouse event integration would supply actual inventory movement.
- Same event ID/content → duplicate. Same aggregate version/payload → duplicate. Conflicting event ID or version → quarantine. Unknown schema version or invalid amounts → quarantine.
- Raw archive/checkpoint bridge is at-least-once: archive, durable inbox ACK, then checkpoint. Crash between ACK/checkpoint may redeliver. The worker makes accepted effects idempotent. No claim of end-to-end exactly-once.
- Rebuild deletes and reconstitutes both read models inside a single transaction from accepted journal only, leaving counters and source history intact.

## Architecture decision records

### ADR 001 — Simplicity over distributed infrastructure in v0.1
**Choice:** SQLite + built-in HTTP, with optional local emulators. **Why:** reviewers can demo it on Windows/macOS/Linux offline without subscription, credentials or dependencies. **Tradeoff:** writer serialization and single-host durability; not a production scale benchmark. **Revisit:** active-active service or multiple workers.

### ADR 002 — Full snapshots, monotonic versions
**Choice:** entity selection by version; older snapshots remain traceable. **Why:** order and inventory states converge after delays or retries. **Tradeoff:** larger events; partial updates need event sourcing or carefully ordered CDC. **Revisit:** large payloads or complex multi-step transitions.

### ADR 003 — At-least-once delivery, idempotent effects
**Choice:** unique event IDs plus aggregate versions, transaction boundary. **Why:** networking retries are expected. **Tradeoff:** journal retention must cover the replay/dedupe horizon; conflicting snapshots require operator review.

### ADR 004 — Minimize services before introducing a lakehouse
**Choice:** relational projections and raw archive first, separate analytics layer only when volume/query needs justify. **Why:** lower operational complexity, cost and time-to-value. **Tradeoff:** analytical workloads could contend with OLTP at scale; evaluate Azure Databricks or Fabric separately based on workload.

## Production hardening checklist

- Entra authentication; server-side tenant authorization and Postgres row-level security. UI tenant filter is NOT a security boundary.
- Managed identity with minimum Event Hubs sender/receiver and Blob data roles, private endpoints/private DNS, secret-free Functions and access to database. TLS everywhere.
- Schema governance, idempotency retention, encryption, retention/deletion requirements, restore drills and durable raw archives.
- Correlation IDs, bounded retries, backpressure, processing lag, freshness SLO, alert routing and error redrive permissions.
- Autoscaling and partition strategy validated via load test; database capacity, query budgets and replica strategy; restore and failover tested in real Azure.
- Budget/alerts are not spending caps. Estimate region-specific costs and get explicit approval before deployment.
