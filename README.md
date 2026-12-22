# Mini Datadog · Pulseboard

An API monitoring platform with a FastAPI control plane, a separate asynchronous probe worker, PostgreSQL history, Redis caching, and a live dashboard.

## Run locally

Requirements: Docker with Compose.

```bash
cp .env.example .env
docker compose up --build -d
```

Open [the dashboard](http://localhost:8000) or [the API docs](http://localhost:8000/docs). Add a public HTTP(S) health endpoint from the dashboard. `GET /health` checks PostgreSQL and Redis.

### Local demo

The demo provides healthy, slow, and failing endpoints. To permit the worker to reach this private Compose service, set `ALLOW_PRIVATE_TARGETS=true` in your local `.env`, then run:

```bash
docker compose --profile demo up --build -d
python3 scripts/seed_demo.py
```

Wait about 30 seconds for the first alert. Restore `ALLOW_PRIVATE_TARGETS=false` and recreate the API and worker when finished with the demo. The private target setting permits access to internal addresses; use it only in a trusted local environment.

## How it works

1. The API stores monitor configurations in PostgreSQL.
2. Workers claim due monitors using row locks and expiring leases. Each check records its outcome, attempts, and elapsed time.
3. Transient failures and HTTP 429/5xx responses are retried with bounded exponential backoff. Latency includes retries and backoff.
4. Consecutive failed or slow checks trigger a firing alert. The first healthy check after an alert emits a recovery event.
5. The dashboard refreshes every five seconds. PostgreSQL computes p50, p95, and p99 for the last hour; Redis caches the aggregate for four seconds.

Set `ALERT_WEBHOOK_URL` in `.env` to deliver alert events to an HTTP endpoint. Delivery is retried up to five times; the payload includes an event ID for deduplication. Without a webhook, alerts remain visible in the dashboard and API.

## API examples

```bash
curl -X POST http://localhost:8000/api/monitors \
  -H 'Content-Type: application/json' \
  -d '{"name":"Example","url":"https://example.com","interval_seconds":30}'
curl http://localhost:8000/api/dashboard
curl http://localhost:8000/api/monitors/1/checks
curl http://localhost:8000/api/alerts
```

The API also supports pausing/resuming and deleting monitors with PATCH and DELETE on `/api/monitors/{id}`.

## Load test

With the stack running, install the Python dependencies in a virtual environment and run:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python scripts/load_test.py --requests 1000 --concurrency 20 > reports/load-test.json
```

The harness measures client observed latency, throughput, and failures against `/api/dashboard` by default. Use `--url` and `--path` to select a different endpoint. See [the report guide](reports/README.md) for interpretation.

## Design boundaries

This is a local portfolio project. The API has no authentication or tenant isolation; keep it on the loopback interface unless you add access controls. Probes reject private addresses by default, resolve destinations through a guarded resolver, and do not follow redirects. Checks and alerts are retained until their monitor is deleted. Production deployments should add migrations, retention policies, authentication, rate limits, and operational telemetry.

## Stop

```bash
docker compose --profile demo down
```

PostgreSQL data persists in the `pgdata` volume.
