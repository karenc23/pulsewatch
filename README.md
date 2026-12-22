# PulseWatch

PulseWatch monitors HTTP endpoints, tracks latency and failures, and sends alerts to Slack or Discord. A sample login app demonstrates detection of repeated failed logins through the same alert pipeline.

Built with Python, FastAPI, PostgreSQL, Redis, and Docker Compose.

![PulseWatch dashboard showing live endpoint health](docs/dashboard.jpg)

The workspace includes an overview with percentile trends, endpoint uptime timelines, searchable monitor inventory, alert history, failed login detection, and a benchmark view. Select a time range to change the overview and monitor aggregates. The monitor detail dialog shows recent checks and lets you pause or resume a monitor.

![PulseWatch monitor inventory with recent uptime and latency trends](docs/monitors.jpg)

## Start the demo

Install Docker with Compose, then run

```bash
cp .env.example .env
```

Set `ALLOW_PRIVATE_TARGETS=true` in `.env` for the local demo. Then run

```bash
docker compose --profile demo up --build -d
python3 scripts/seed_demo.py
```

Open [the dashboard](http://localhost:8000) or the [API docs](http://localhost:8000/docs). If you changed `API_PORT`, pass the corresponding URL with `--api` to the seed script.

The seed script creates healthy, slow, failing, and login monitors. To trigger a security alert, send five failed logins to the sample app within 60 seconds.

```bash
for attempt in {1..5}; do
  curl -s -X POST http://localhost:8001/login \
    -H 'Content-Type: application/json' \
    -d '{"username":"demo","password":"incorrect"}'
done
```

The sample credentials are `demo` and `demo`. The app sends only a source identifier and monitor ID to the event API. PulseWatch stores a keyed hash of the source and suppresses repeated alerts for 60 seconds.

## Architecture

```mermaid
flowchart LR
    Browser[Dashboard] --> API[FastAPI]
    API --> PG[(PostgreSQL)]
    API --> Redis[(Redis cache)]
    Worker[Probe worker] --> PG
    Worker --> Targets[HTTP endpoints]
    Demo[Sample login app] -->|Failed login event| API
    Worker -->|Alert webhook| Chat[Slack or Discord]
```

Workers claim due monitors using PostgreSQL row locks and expiring leases. Checks record the outcome, elapsed time, and attempts. Network errors and HTTP 429 or 5xx responses use bounded exponential backoff. Latency includes retries and backoff.

Consecutive slow or failed checks trigger an alert. A healthy check after an alert emits a recovery event. The workspace refreshes every 15 seconds and displays p50, p95, and p99 for the selected time range. Redis caches analytics for five seconds. The original dashboard route uses a four second cache.

## Alert delivery

Set `ALERT_WEBHOOK_URL` in `.env` and choose `WEBHOOK_FORMAT=slack` or `WEBHOOK_FORMAT=discord`. Use `generic` for a JSON webhook that accepts event IDs, monitor IDs, kinds, and messages. Delivery retries up to five times. Without a webhook, alerts remain available in the dashboard and API.

## Tests and CI

GitHub Actions builds the Compose stack and runs unit and integration tests on every push and pull request. To run the same tests locally with the demo stack active, use

```bash
docker compose exec -T -e TEST_BASE_URL=http://api:8000 api \
  python -m unittest discover -s tests -v
```

Tests cover retry behavior, URL validation, source hashing, worker checks, and concurrent security alerts.

## Load test

The [original burst baseline](reports/load-test.json) recorded 1,000 requests at concurrency 20 with zero failures. The generator ran inside the API container against the cached dashboard with three demo monitors.

### Sustained benchmark

The sustained benchmark uses 50 mock endpoints checked every 10 seconds. It targets `GET /api/dashboard` with 20 concurrent clients and no delay between requests. Each client waits for its response before sending the next request.

The [five minute report](reports/sustained-load.json) recorded **239,366 requests**, **797.83 requests/sec**, and **zero failures**. Latency was **16.65 ms p50**, **74.44 ms p95**, and **126.87 ms p99**. The worker recorded 1,450 successful checks across all 50 monitors during the run, with an average gap of 10.32 seconds between checks.

The host was an Apple M5 with 10 logical CPUs and 16 GiB RAM, running macOS 26.2. Docker Engine 29.3.1 had 10 CPUs and about 7.65 GiB RAM allocated. The generator ran in a separate container on the same host. The API used one Uvicorn process with access logging disabled. These measurements describe this local setup.

The p95 latency is the time within which 95% of observed requests completed. The dashboard uses a four second Redis cache, so this benchmark measures the cached dashboard path with periodic database refreshes.

The newer interactive views also request `GET /api/insights`, which aggregates trend buckets and recent checks. The recorded benchmark predates that endpoint and does not measure its cost.

### Analytics benchmark

The [analytics results](reports/analytics/summary.json) cover eight five minute runs of `GET /api/insights`. Each used 20 concurrent closed-loop clients, 50 or 100 active mock monitors, and a 1 hour or 24 hour window. All runs recorded zero HTTP failures.

| Monitors | Window | Cache | Req/sec | HTTP p50 | HTTP p95 | HTTP p99 | PostgreSQL p95 per response |
|---:|---|---|---:|---:|---:|---:|---:|
| 50 | 1h | Warm | 109.06 | 157.18 ms | 262.97 ms | 780.85 ms | 0 ms |
| 50 | 1h | Forced miss | 52.89 | 371.35 ms | 439.72 ms | 507.72 ms | 207.85 ms |
| 50 | 24h | Warm | 105.06 | 171.40 ms | 201.02 ms | 883.90 ms | 0 ms |
| 50 | 24h | Forced miss | 38.95 | 506.26 ms | 624.87 ms | 686.94 ms | 375.87 ms |
| 100 | 1h | Warm | 53.36 | 338.65 ms | 626.27 ms | 1,390.97 ms | 257.51 ms |
| 100 | 1h | Forced miss | 24.42 | 781.20 ms | 1,140.38 ms | 1,391.12 ms | 509.05 ms |
| 100 | 24h | Warm | 44.87 | 338.06 ms | 1,219.73 ms | 2,671.57 ms | 614.85 ms |
| 100 | 24h | Forced miss | 16.69 | 1,163.32 ms | 1,546.72 ms | 1,983.91 ms | 979.55 ms |

PostgreSQL time is the sum of cursor execution round trips per response. Cache hits contribute zero. Individual query percentiles and cache hit counts are in each run's JSON file. The warm runs include normal cache expiration and concurrent misses. Forced misses skip Redis reads and recompute every response.

The host was an Apple M5 with 10 logical CPUs and 16 GiB RAM on macOS 26.2. Docker 29.3.1 had 10 CPUs and approximately 7.65 GiB RAM. The generator ran in a separate container on the same host. The stack used one Uvicorn process with access logging disabled.

The database contained synthetic one-minute historical checks for the previous 24 hours, plus live probes scheduled every 10 seconds. These results describe this local dataset and hardware. The 100-monitor, 24-hour forced-miss run shows the cost of recomputing analytics under concurrent load.

To reproduce the matrix, copy `.env.example` to `.env` and run

```bash
python3 scripts/benchmark_insights.py --output-dir reports/analytics-new
```

The isolated stack is removed after the run. The full matrix takes at least 40 minutes. See the [measurement guide](reports/README.md#analytics-benchmark) for details.

To reproduce it, enable `ALLOW_PRIVATE_TARGETS=true` in your local `.env` and run

```bash
export API_PORT=18010 DEMO_PORT=18011
docker compose -p pulsewatch-benchmark -f compose.yaml -f compose.benchmark.yaml --profile demo up --build -d --wait
docker compose -p pulsewatch-benchmark -f compose.yaml -f compose.benchmark.yaml --profile demo exec -T api \
  python scripts/seed_mock.py --api http://api:8000 --count 50 --interval 10
docker compose -p pulsewatch-benchmark -f compose.yaml -f compose.benchmark.yaml --profile demo run --build --rm -T load \
  > reports/sustained-load.json
docker compose -p pulsewatch-benchmark -f compose.yaml -f compose.benchmark.yaml --profile demo down
```

The load generator runs in a separate container on the same Docker host. The report includes 30 second windows to show how throughput and latency vary over the run. The benchmark stack uses its own PostgreSQL volume.

To measure your own environment, install the Python dependencies in a virtual environment and run

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python scripts/load_test.py --requests 1000 --concurrency 20 > reports/load-test.json
```

Use `--url` and `--path` to select a different target. See the [report guide](reports/README.md) for measurement details.

## API

```bash
curl -X POST http://localhost:8000/api/monitors \
  -H 'Content-Type: application/json' \
  -d '{"name":"Example","url":"https://example.com","interval_seconds":30}'
curl http://localhost:8000/api/dashboard
curl http://localhost:8000/api/alerts
```

The API supports pausing, resuming, and deleting monitors. Open `/docs` for the full API reference.

## Local development boundaries

The API has no user authentication or tenant isolation and binds to loopback in Compose. Private targets are blocked by default. The demo enables them for communication within the Compose network. Restore `ALLOW_PRIVATE_TARGETS=false` and recreate the API and worker when using public targets.

Change `SECURITY_EVENT_TOKEN` from the local example value before using the event endpoint outside the demo. The token authenticates event submissions. Production deployments would also need access controls, data retention, migrations, and rate limits.

Stop the stack with

```bash
docker compose --profile demo down
```

PostgreSQL data persists in the `pgdata` volume.
