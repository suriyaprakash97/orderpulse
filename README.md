# OrderPulse — resilient retail data platform

A hands-on architecture showcase for a fictional omnichannel retailer. Demonstrate reliable ingestion, data quality, idempotency, failure recovery and rebuildable business projections **without paid Azure compute or storage**.

> This is an original synthetic portfolio project, not a production deployment or a client system. No real customer data or credentials are required. Deployment is limited to Azure Static Web Apps Free hosting. The production-style Azure backend blueprint is deliberately not provisioned.

![OrderPulse dashboard showing synthetic events, pipeline health, replay and business projections](docs/preview.png)

## Interactive browser showcase

**[Open the live Azure-hosted OrderPulse architecture lab](https://delightful-moss-089093610.5.azurestaticapps.net/)**

The primary public demo is deployed on Azure Static Web Apps, Free plan, from this GitHub repository using GitHub Actions. The earlier [GitHub Pages build](https://suriyaprakash97.github.io/orderpulse/) is retained as a manual fallback. Both versions run the same Python event contract, transactional SQLite store, deduplication, quarantine and replay code using Pyodide (WebAssembly) in a dedicated browser worker. This is actual local processing, not a prerecorded dashboard or a JavaScript approximation. Each visitor has an isolated, synthetic in-memory filesystem; refreshing resets the lab. Azure hosts only the static assets; no paid Azure compute, Event Hubs, storage account, database or multi-user server operates behind the demo.

The build downloads and integrity-checks the pinned Pyodide runtime and SQLite wheel, then hosts them alongside the app. Visitors need no third-party CDN access. The first visit can take a moment. For durable restart recovery, offline operation and local API access, run the Python HTTP application below instead. The public demo is a real Azure-hosted static application, not a deployed backend reference architecture; its p95 is a browser-local observation, not a cloud benchmark.

Build locally (internet needed for initial pinned dependencies): `python scripts/build_web.py`, then `python -m http.server 8000 --directory dist/site` and open http://127.0.0.1:8000. The Azure workflow runs the Python tests, assembles this static artifact and uploads it to the existing Free-tier Static Web App with its repository-scoped deployment secret. It does not provision other Azure infrastructure. The GitHub Pages workflow remains available for manual fallback. No Functions API is configured.

## Run in 30 seconds

Python 3.10+; no pip dependencies, containers, Azure subscription, credentials or network services.

```bash
python -m orderpulse --seed
```

Open **http://127.0.0.1:8080**. Use a different port with `--port 8081`, or a separate database with `--db data/another.sqlite`. Stop with Ctrl+C; data persists on restart. The UI is bound to localhost and not authenticated: do not expose it to a network.

## What you can demonstrate

- Generate stores, orders and stock snapshots, with multiple tenants and out-of-order arrivals.
- Pause/resume worker, queue real events durably and watch a backlog drain.
- Duplicates are ignored, invalid or conflicting messages quarantined.
- Event trace with correlation IDs, raw payload inspector and linked repair submissions.
- Atomic replay from accepted history, without double-counting.
- Current fulfilled sales and open-order stock reservations.
- Local metrics, queue latency and explicit architecture decisions.

Start with the [five-minute walkthrough](docs/demo.md). See [architecture, ADRs, cloud mapping and production gaps](docs/architecture.md) and [workload/cost model](docs/cost-model.md).

## Test

```bash
python -m unittest discover -s tests -v
python -m compileall -q orderpulse azure_lab tests
```

The tests also exercise the browser bridge and cover malformed contracts, amount validation, duplicate and version conflicts, correction lineage, out-of-order snapshots, paused/restarted processing, rollback on database failure, replay equivalence, tenant key isolation, stock exposure and the local HTTP flow. Tenant filter is a demo view, not a production security control.

**Browser verification:** a separate Chromium/Playwright check exercised pause, queue, resume, duplicate/invalid injection, correction, replay, tenant selector, mobile layout, and absence of external browser requests. To rerun, install Playwright locally (`npm install --no-save playwright`, then `npx playwright install chromium`), start a fresh DB at port 18380 with `python -m orderpulse --db data/browser-test.sqlite --port 18380 --seed`, and in another terminal run `node tests/browser.cjs`. Use a new DB path on each run; this test expects exactly 40 initial orders.

## Optional: Azure emulators (no cloud access)

The default demo is portable and requires no Docker. For a more realistic integration, `compose.azure-lab.yaml` provides Microsoft's Event Hubs emulator and Azurite. All ports are localhost-only and SDK endpoints are explicitly loopback. Internet is needed for initial Docker image and package downloads, not for runtime Azure usage. **This optional profile is supplied but has not been integration-tested here (Docker unavailable).**

1. Install Docker with Compose and Python. Read [Microsoft emulator license and setup guidance](https://learn.microsoft.com/en-us/azure/event-hubs/test-locally-with-event-hub-emulator) and accept the emulator license yourself if you agree. Set `ACCEPT_EULA=Y` in your shell or `.env` only then.
2. Run `docker compose -f compose.azure-lab.yaml up -d`.
3. In a virtual environment, install optional packages: `python -m pip install -r azure_lab/requirements.txt`.
4. Start the core UI without seed: `python -m orderpulse --db data/azure-lab.sqlite`.
5. In another terminal run `python -m azure_lab.bridge consume`, then in a third run `python -m azure_lab.bridge publish --count 20`.
6. Observe accepted events in the dashboard and raw blobs/checkpoints in local Azurite. If a partition's archive or inbox write fails, it blocks checkpoint advancement; restore the local service and restart the consumer.
7. Stop consumer/UI and run `docker compose -f compose.azure-lab.yaml down`. The local Azurite volume remains for inspection (do not delete it unless you want to discard the emulator data).

Optional Azure Functions Core Tools: from the repository root install the package locally (`python -m pip install -e .` in the optional virtualenv). Copy `azure_lab/local.settings.example.json` to `azure_lab/local.settings.json`. From `azure_lab/` run `func start` and POST a synthetic event to `http://localhost:7071/api/retail-events`. The function only publishes to the local emulator; it rejects cloud-hosted invocation and non-emulator storage settings. The bridge consumer handles archival/checkpointing. Core Tools integration is also unverified here. Never use the optional lab for production deployment.

## Source layout

```text
orderpulse/      Contracts, durable store, generator, HTTP/UI worker, web dashboard
tests/           Standard-library unit and integration tests
azure_lab/       Optional Event Hubs/Azurite bridge and local Functions adapter
infra/           Bicep starter blueprint (compile/review only; no deploy workflow)
docs/            Architecture, trade-offs, presentation walkthrough, workload/cost model
.github/         Test CI, Azure Static Web Apps deployment and manual Pages fallback
web_demo/        Browser worker and request transport
scripts/         Builds public demo from shared Python/UI source
```

The Bicep template is a starting point, not a production landing zone. Deploying cloud resources costs money; it must be explicitly reviewed and authorized before any live deployment. Production auth, private networking, Postgres, Functions scaling and monitoring are design extensions, not working cloud services in this sample.
