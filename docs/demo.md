# Five-minute demo script

For a live portfolio demo the browser version runs the real Python/SQLite code with session-only storage. For database persistence across restarts, use the local version.

1. Start with `python -m orderpulse --seed`; open http://127.0.0.1:8080. Explain source → durable inbox → validated journal → projections.
2. Generate 40 synthetic orders. Some versions arrive out of sequence; the latest state wins. Filter one tenant and compare store sales and stock reservations.
3. Hit **Pause worker**. Generate again. Pending rises; sales do not change. Close/restart application with the same DB if you want to show persistence. Resume; the backlog drains.
4. Hit **Inject duplicate**. The duplicate count rises without changing sales/order counts. Hit **Inject invalid**. The quarantine count rises; existing orders stay correct. Inspect the raw payload, repair the schema version, and submit. Its correct event is recognized as the same business version; original invalid record remains.
5. Hit **Replay journal**. Accepted-event history is retained, read models are rebuilt atomically, and totals stay stable. Explain the architecture decisions, Azure mapping, security boundaries and capacity/cost calculations.

Always demonstrate using synthetic data. Do not claim the local throughput or p95 queue latency is the cloud platform's benchmark. The first minute can be recorded offline; deploy the reference architecture only if a future customer funds a scoped environment.
