"""Create monitors for the optional Compose demo service."""
import argparse
import json
import urllib.request

parser = argparse.ArgumentParser()
parser.add_argument("--api", default="http://localhost:8000")
parser.add_argument("--target", default="http://demo:8001")
args = parser.parse_args()
with urllib.request.urlopen(args.api + "/api/monitors") as response:
    existing = {m["url"] for m in json.load(response)}
for name in ("healthy", "slow", "failing", "login/health"):
    url = args.target.rstrip("/") + "/" + name
    if url in existing:
        continue
    label = "Demo login" if name == "login/health" else "Demo " + name
    body = json.dumps({"name": label, "url": url, "interval_seconds": 10,
                       "timeout_seconds": 3, "retries": 1, "latency_threshold_ms": 1000,
                       "failure_threshold": 2}).encode()
    request = urllib.request.Request(args.api + "/api/monitors", data=body,
                                     headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request) as response:
        print("Created", json.load(response)["name"])
