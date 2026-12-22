"""Exercise the monitoring API and write a JSON report to stdout."""
import argparse
import asyncio
from collections import Counter
import json
import math
import time
from datetime import datetime, timezone
import httpx

def percentile(values, p):
    if not values:
        return None
    return round(sorted(values)[max(0, math.ceil(p * len(values)) - 1)], 2)

async def run(args):
    latencies = []
    errors = Counter()
    cache_statuses = Counter()
    query_ms = []
    db_request_ms = []
    buckets = {}
    timestamp = datetime.now(timezone.utc).isoformat()
    headers = {"X-PulseWatch-Force-Miss": "1"} if args.force_cache_miss else {}
    async with httpx.AsyncClient(base_url=args.url, timeout=args.timeout, trust_env=False, headers=headers,
                                  limits=httpx.Limits(max_connections=args.concurrency,
                                                      max_keepalive_connections=args.concurrency)) as client:
        started = time.perf_counter()
        deadline = started + args.duration if args.duration else None
        async def request():
            begin = time.perf_counter()
            error = None
            try:
                response = await client.get(args.path)
                if response.status_code >= 400:
                    error = str(response.status_code)
                cache_status = response.headers.get("X-Insights-Cache")
                if cache_status:
                    cache_statuses[cache_status] += 1
                    raw_times = response.headers.get("X-Postgres-Query-Ms", "")
                    times = [float(t) for t in raw_times.split(",") if t]
                    query_ms.extend(times)
                    db_request_ms.append(sum(times))
            except httpx.HTTPError as exc:
                error = type(exc).__name__
            end = time.perf_counter()
            latency = (end - begin) * 1000
            latencies.append(latency)
            bucket = buckets.setdefault(int((end - started) // 30), {"count": 0, "failures": 0, "latencies": []})
            bucket["count"] += 1
            bucket["latencies"].append(latency)
            if error:
                errors[error] += 1
                bucket["failures"] += 1
        if deadline:
            async def user():
                while time.perf_counter() < deadline:
                    await request()
            await asyncio.gather(*(user() for _ in range(args.concurrency)))
        else:
            semaphore = asyncio.Semaphore(args.concurrency)
            async def limited_request():
                async with semaphore:
                    await request()
            await asyncio.gather(*(limited_request() for _ in range(args.requests)))
        elapsed = time.perf_counter() - started
    windows = [{"start_second": index * 30, "requests": b["count"],
                "failures": b["failures"], "p95_ms": percentile(b["latencies"], .95)}
               for index, b in sorted(buckets.items())]
    result = {"timestamp_utc": timestamp, "target": args.url + args.path,
            "mode": "duration" if deadline else "requests",
            "requested_duration_seconds": args.duration, "requests": len(latencies),
            "concurrency": args.concurrency, "elapsed_seconds": round(elapsed, 3),
            "requests_per_second": round(len(latencies) / elapsed, 2),
            "failures": sum(errors.values()), "latency_ms": {"p50": percentile(latencies, .5),
            "p95": percentile(latencies, .95), "p99": percentile(latencies, .99)},
            "error_counts": dict(errors), "windows_30_seconds": windows}
    if cache_statuses or args.force_cache_miss:
        def distribution(values):
            return {"count": len(values), "p50": percentile(values, .5),
                    "p95": percentile(values, .95), "p99": percentile(values, .99)}
        result["insights"] = {"cache_responses": dict(cache_statuses),
            "postgres_query_ms": distribution(query_ms),
            "postgres_total_ms_per_response": distribution(db_request_ms)}
    return result

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://localhost:8000")
    parser.add_argument("--path", default="/api/dashboard")
    parser.add_argument("--requests", type=int, default=1000)
    parser.add_argument("--duration", type=int, help="Run for this many seconds using closed-loop users")
    parser.add_argument("--concurrency", type=int, default=20)
    parser.add_argument("--timeout", type=float, default=15)
    parser.add_argument("--force-cache-miss", action="store_true",
                        help="Request a cache miss from an isolated benchmark-mode API")
    args = parser.parse_args()
    if args.requests < 1 or args.concurrency < 1 or args.timeout <= 0 or (args.duration is not None and args.duration < 1):
        parser.error("requests, concurrency and duration must be positive")
    print(json.dumps(asyncio.run(run(args)), indent=2))
