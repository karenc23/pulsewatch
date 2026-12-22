# Load test report

Run the command in the root README to produce `reports/load-test.json`. Record the host resources, monitor count, Docker version, and whether the cache was warm alongside the result.

The report measures end-to-end HTTP requests from a single client. Percentiles use the nearest rank over all requests, including failures. Throughput is completed requests divided by elapsed wall time. This is a local baseline, not a capacity estimate for a production deployment.

The checked-in baseline used Docker Compose with three demo monitors. The load generator ran inside the API container and reached the dashboard over the Compose network. It therefore shares resources with the API and measures a warm Redis cache. Docker Engine 29.3.1 was used; results depend on host resources and concurrent workloads.

The sustained benchmark uses a separate load generator container, 50 mock monitors, and closed-loop clients. Its 30 second windows group requests by completion time. See the root README for reproduction instructions and host specifications.
