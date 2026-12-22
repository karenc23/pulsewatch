"""Run isolated analytics benchmarks. Requires Docker Compose and a local .env."""
import argparse
import json
import os
import platform
from pathlib import Path
import subprocess
import time
import uuid

ROOT = Path(__file__).resolve().parents[1]

def capture(command, **kwargs):
    return subprocess.run(command, cwd=ROOT, text=True, capture_output=True, check=True, **kwargs).stdout.strip()

def host_context():
    def sysctl(key):
        try:
            return capture(["sysctl", "-n", key])
        except (OSError, subprocess.CalledProcessError):
            return None
    docker = capture(["docker", "info", "--format", "{{.NCPU}}|{{.MemTotal}}|{{.ServerVersion}}"]).split("|")
    return {"system": platform.platform(), "cpu": sysctl("machdep.cpu.brand_string") or platform.processor(),
            "logical_cpus": os.cpu_count(), "host_memory_bytes": sysctl("hw.memsize"),
            "docker_cpus": int(docker[0]), "docker_memory_bytes": int(docker[1]),
            "docker_engine": docker[2], "generator": "Separate container on the same Docker host",
            "api": "One Uvicorn process, access logging disabled"}

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--duration", type=int, default=300)
    parser.add_argument("--concurrency", type=int, default=20)
    parser.add_argument("--counts", nargs="+", type=int, default=[50, 100])
    parser.add_argument("--windows", nargs="+", choices=["1h", "24h"], default=["1h", "24h"])
    parser.add_argument("--modes", nargs="+", choices=["warm", "forced-miss"], default=["warm", "forced-miss"])
    parser.add_argument("--output-dir", default="reports/analytics")
    args = parser.parse_args()
    if args.duration < 1 or args.concurrency < 1 or any(not 1 <= n <= 1000 for n in args.counts):
        parser.error("Duration, concurrency and monitor counts must be positive")
    if args.counts != sorted(set(args.counts)):
        parser.error("Monitor counts must be unique and increasing")
    if not (ROOT / ".env").exists():
        parser.error("Copy .env.example to .env before running the benchmark")
    out = Path(args.output_dir)
    if not out.is_absolute():
        out = ROOT / out
    if out.exists() and any(out.iterdir()):
        parser.error("Output directory must be empty")
    out.mkdir(parents=True, exist_ok=True)
    project = "pulsewatch-analytics-" + uuid.uuid4().hex[:8]
    env = dict(os.environ, API_PORT="0", DEMO_PORT="0", POSTGRES_PASSWORD="monitor_benchmark")
    compose = ["docker", "compose", "-p", project, "-f", "compose.yaml",
               "-f", "compose.benchmark.yaml", "--profile", "demo"]
    def dc(*parts):
        try:
            return capture([*compose, *parts], env=env)
        except subprocess.CalledProcessError as exc:
            print(exc.stderr[-4000:], flush=True)
            raise
    summary = {"host": host_context(), "duration_seconds": args.duration,
        "concurrent_clients": args.concurrency,
        "history": "Synthetic checks at one minute intervals for the previous 24h, plus live probes every 10s",
        "cache": "Warm uses normal 5s TTL. Forced miss skips each Redis read and recomputes, then writes the cache.",
        "runs": []}
    def save_summary():
        (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print("Starting isolated Compose project " + project, flush=True)
    try:
        dc("up", "--build", "-d", "--wait")
        dc("build", "load")
        for count in args.counts:
            dc("exec", "-T", "api", "python", "scripts/seed_mock.py", "--api", "http://api:8000",
               "--count", str(count), "--interval", "10")
            history = json.loads(dc("exec", "-T", "api", "python", "-m", "scripts.seed_benchmark_history"))
            for window in args.windows:
                for mode in args.modes:
                    key = f"{count}-{window}-{mode}"
                    print("Starting " + key, flush=True)
                    dc("exec", "-T", "redis", "redis-cli", "DEL", "insights:" + window)
                    if mode == "warm":
                        dc("exec", "-T", "api", "python", "-c",
                           "import httpx; httpx.get('http://api:8000/api/insights?window=" + window +
                           "', timeout=120).raise_for_status()")
                    command = ["run", "--rm", "-T", "load", "python", "scripts/load_test.py",
                               "--url", "http://api:8000", "--path", "/api/insights?window=" + window,
                               "--duration", str(args.duration), "--concurrency", str(args.concurrency),
                               "--timeout", "60"]
                    if mode == "forced-miss":
                        command.append("--force-cache-miss")
                    report = json.loads(dc(*command))
                    report["scenario"] = {"monitors": count, "window": window, "cache_mode": mode, **history}
                    filename = key + ".json"
                    (out / filename).write_text(json.dumps(report, indent=2) + "\n")
                    summary["runs"].append({"file": filename, "monitors": count, "window": window,
                        "cache_mode": mode, "requests_per_second": report["requests_per_second"],
                        "p95_ms": report["latency_ms"]["p95"], "failures": report["failures"],
                        "insights": report.get("insights")})
                    save_summary()
                    print("Finished " + key + " · " + str(report["requests_per_second"]) + " req/s", flush=True)
    finally:
        # Only the uniquely named stack created above is removed.
        dc("down", "-v", "--remove-orphans")
        print("Stopped isolated project " + project, flush=True)

if __name__ == "__main__":
    main()
