# Workload & cost model (illustrative, no Azure deployment)

A retailer with 100 stores, 300 orders/store/day and two snapshots per order generates 60,000 order events/day. At 1 KB/event that is ~60 MB/day, ~1.8 GB/30 days of raw order events before storage overhead, stock events, retries and metadata. Average load is ~0.7 events/s; a 5× burst is ~3.5 events/s. Measure real peaks, event size distribution and API traffic before sizing.

Illustrative budget line items, using regional quotes at time of engagement:

| Cost driver | Formula |
|---|---|
| Event Hubs | provisioned throughput units × hours × rate + billable ingress units × rate |
| Blob archive | retained GB × storage rate + operations × transaction rate + egress |
| Functions | invocations and GB-seconds beyond applicable grants |
| PostgreSQL | provisioned vCore-hours + disk + backup beyond allowance |
| Network and access | private endpoints, APIM tier, data egress |
| Monitoring | GB ingested, retention, dashboards/alerts |

Do not treat trial grants or budgets as hard spending limits. This local version uses no billable Azure resources; even an empty cloud namespace or database can accrue charges. The customer owns the production subscription, agreement, region, load assumptions and approved budget. Use the official Azure Pricing Calculator for a quote once those inputs are known: https://azure.microsoft.com/pricing/calculator/
