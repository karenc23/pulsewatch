import asyncio
import ipaddress
import socket
import time
from urllib.parse import urlsplit
import aiohttp
from aiohttp.abc import AbstractResolver
from .config import ALLOW_PRIVATE

def validate_url(url: str):
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.username or parts.password:
        raise ValueError("Use an HTTP(S) URL without credentials")
    try:
        _ = parts.port
    except ValueError as exc:
        raise ValueError("Invalid port") from exc
    try:
        address = ipaddress.ip_address(parts.hostname)
    except ValueError:
        return
    if not ALLOW_PRIVATE and not address.is_global:
        raise ValueError("Private targets are disabled")

class SafeResolver(AbstractResolver):
    async def resolve(self, host, port=0, family=socket.AF_INET):
        infos = await asyncio.get_running_loop().getaddrinfo(
            host, port, family=family, type=socket.SOCK_STREAM)
        results = []
        for fam, _, proto, _, sockaddr in infos:
            address = ipaddress.ip_address(sockaddr[0])
            if not ALLOW_PRIVATE and not address.is_global:
                raise OSError("Private targets are disabled")
            results.append({"hostname": host, "host": sockaddr[0], "port": port,
                            "family": fam, "proto": proto, "flags": socket.AI_NUMERICHOST})
        return results

    async def close(self):
        pass

def client():
    return aiohttp.ClientSession(
        connector=aiohttp.TCPConnector(resolver=SafeResolver(), use_dns_cache=False),
        trust_env=False)

async def probe(session, url, timeout, retries):
    started = time.perf_counter()
    status, error = None, None
    for attempt in range(1, retries + 2):
        try:
            validate_url(url)
            async with session.get(url, timeout=aiohttp.ClientTimeout(total=timeout),
                                   allow_redirects=False) as response:
                status = response.status
                success = 200 <= status < 300
                error = None if success else f"HTTP {status}"
                retryable = status >= 500 or status == 429
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError, OSError) as exc:
            status, success, error, retryable = None, False, type(exc).__name__, True
        if success or not retryable or attempt > retries:
            break
        await asyncio.sleep(min(0.25 * 2 ** (attempt - 1), 2))
    return dict(latency_ms=round((time.perf_counter() - started) * 1000, 2),
                status_code=status, success=success, attempts=attempt, error=error)

async def notify(session, url, payload):
    validate_url(url)
    async with session.post(url, json=payload, timeout=aiohttp.ClientTimeout(total=8),
                            allow_redirects=False) as response:
        return 200 <= response.status < 300
