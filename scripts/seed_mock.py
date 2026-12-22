"""Create a reproducible set of mock endpoint monitors for a benchmark."""
import argparse
import json
import urllib.request

parser = argparse.ArgumentParser()
parser.add_argument("--api", default="http://localhost:8000")
parser.add_argument("--target", default="http://demo:8001")
parser.add_argument("--count", type=int, default=50)
parser.add_argument("--interval", type=int, default=10)
args = parser.parse_args()
if not 1 <= args.count <= 1000:
    parser.error("count must be between 1 and 1000")
with urllib.request.urlopen(args.api + "/api/monitors") as response:
    existing = {m["url"] for m in json.load(response)}
for ident in range(1, args.count + 1):
    url = f"{args.target}/mock/{ident}"
    if url in existing:
        continue
    body = json.dumps({"name": f"Mock {ident:03}", "url": url,
                       "interval_seconds": args.interval, "timeout_seconds": 3,
                       "retries": 0, "latency_threshold_ms": 1000}).encode()
    request = urllib.request.Request(args.api + "/api/monitors", data=body,
                                     headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request) as response:
        json.load(response)
print(f"Ready: {args.count} mock monitors")
