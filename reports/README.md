# Load test report

Run the command in the root README to produce `reports/load-test.json`. Record the host resources, monitor count, Docker version, and whether the cache was warm alongside the result.

The report measures end-to-end HTTP requests from a single client. Percentiles use the nearest rank over all requests, including failures. Throughput is completed requests divided by elapsed wall time. This is a local baseline, not a capacity estimate for a production deployment.

The checked-in baseline used Docker Compose with three demo monitors. The load generator ran inside the API container and reached the dashboard over the Compose network. It therefore shares resources with the API and measures a warm Redis cache. Docker Engine 29.3.1 was used; results depend on host resources and concurrent workloads.

The sustained benchmark uses a separate load generator container, 50 mock monitors, and closed-loop clients. Its 30 second windows group requests by completion time. See the root README for reproduction instructions and host specifications.

## Analytics benchmark

The analytics benchmark targets `GET /api/insights` with 50 and 100 active monitors, using 1 hour and 24 hour windows. Each scenario runs for five minutes with 20 closed-loop clients.

The isolated stack generates synthetic one-minute historical checks for the previous 24 hours. The worker also probes the mock endpoints every 10 seconds during the run. History is generated for benchmarking and does not represent observed production traffic.

Warm runs prefill Redis and use the normal five second cache lifetime. Forced-miss runs skip every cache read and still write the computed response to Redis. This measures the recomputation path under load, including concurrent misses.

PostgreSQL timings come from SQLAlchemy cursor execution events. The report includes percentiles for individual query round trips and the sum per response. These timings exclude connection pool wait and response serialization. Cache hits have zero query time. Failed requests without timing headers are excluded from the database timing distributions.

With Docker Compose installed and a local `.env` copied from `.env.example`, run

```bash
python3 scripts/benchmark_insights.py --output-dir reports/analytics-new
```

The script creates a uniquely named Compose project, writes each result as it completes, and removes that project's containers and volumes afterward. Choose an empty output directory for each run. The full matrix takes at least 40 minutes.
