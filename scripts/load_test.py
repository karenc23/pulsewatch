"""Exercise the monitoring API; writes a JSON report to stdout."""
import argparse
import asyncio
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
    semaphore = asyncio.Semaphore(args.concurrency)
    latencies, failures = [], []
    async with httpx.AsyncClient(base_url=args.url, timeout=15,
                                  limits=httpx.Limits(max_connections=args.concurrency)) as client:
        async def request():
            async with semaphore:
                start = time.perf_counter()
                try:
                    response = await client.get(args.path)
                    if response.status_code >= 400:
                        failures.append(str(response.status_code))
                except httpx.HTTPError as exc:
                    failures.append(type(exc).__name__)
                latencies.append((time.perf_counter() - start) * 1000)
        started = time.perf_counter()
        await asyncio.gather(*(request() for _ in range(args.requests)))
        elapsed = time.perf_counter() - started
    return {"timestamp_utc": datetime.now(timezone.utc).isoformat(), "target": args.url + args.path,
            "requests": args.requests, "concurrency": args.concurrency,
            "elapsed_seconds": round(elapsed, 3), "requests_per_second": round(args.requests / elapsed, 2),
            "failures": len(failures), "latency_ms": {"p50": percentile(latencies, .5),
            "p95": percentile(latencies, .95), "p99": percentile(latencies, .99)},
            "error_types": sorted(set(failures))}

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://localhost:8000")
    parser.add_argument("--path", default="/api/dashboard")
    parser.add_argument("--requests", type=int, default=1000)
    parser.add_argument("--concurrency", type=int, default=20)
    args = parser.parse_args()
    if args.requests < 1 or args.concurrency < 1:
        parser.error("requests and concurrency must be positive")
    print(json.dumps(asyncio.run(run(args)), indent=2))
