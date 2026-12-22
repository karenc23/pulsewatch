from datetime import datetime, timedelta, timezone
from typing import Literal
from fastapi import APIRouter, Request, Response
from redis.exceptions import RedisError
from sqlalchemy import Integer, cast, func, select, text
from .db import Check, LoginFailure, Monitor, Session
from .config import INSIGHTS_BENCHMARK_MODE
import json

router = APIRouter()
WINDOWS = {"1h": (1, 30), "6h": (6, 300), "24h": (24, 1800)}

@router.get("/api/insights")
async def insights(request: Request, response: Response, window: Literal["1h", "6h", "24h"] = "1h"):
    cache = request.app.state.cache
    key = f"insights:{window}"
    forced = INSIGHTS_BENCHMARK_MODE and request.headers.get("X-PulseWatch-Force-Miss") == "1"
    cache_status = "FORCED_MISS" if forced else "MISS"
    if not forced:
        try:
            cached = await cache.get(key)
            if cached:
                response.headers["X-Insights-Cache"] = "HIT"
                return json.loads(cached)
        except RedisError:
            cache_status = "UNAVAILABLE"
    response.headers["X-Insights-Cache"] = cache_status
    hours, step = WINDOWS[window]
    since = datetime.now(timezone.utc) - timedelta(hours=hours)
    async with Session() as db:
        monitors = (await db.scalars(select(Monitor).order_by(Monitor.id))).all()
        stats = (await db.execute(select(
            Check.monitor_id, func.count(Check.id), func.sum(cast(Check.success, Integer)),
            *(func.percentile_cont(p).within_group(Check.latency_ms) for p in (.5, .95, .99))
        ).where(Check.checked_at >= since).group_by(Check.monitor_id))).all()
        by_id = {r[0]: r for r in stats}
        ranked = select(Check.monitor_id, Check.checked_at, Check.latency_ms, Check.success,
            func.row_number().over(partition_by=Check.monitor_id,
                order_by=(Check.checked_at.desc(), Check.id.desc())).label("rank")
        ).where(Check.checked_at >= since).subquery()
        samples = (await db.execute(select(ranked).where(ranked.c.rank <= 24)
                                    .order_by(ranked.c.monitor_id, ranked.c.checked_at))).all()
        recent = {}
        for r in samples:
            recent.setdefault(r.monitor_id, []).append({
                "at": r.checked_at.isoformat(), "latency_ms": round(r.latency_ms, 1), "success": r.success})
        series = (await db.execute(text("""
            SELECT to_timestamp(floor(extract(epoch FROM checked_at) / CAST(:step AS double precision))
                   * CAST(:step AS double precision)) AS bucket,
                   percentile_cont(0.5) WITHIN GROUP (ORDER BY latency_ms) AS p50,
                   percentile_cont(0.95) WITHIN GROUP (ORDER BY latency_ms) AS p95,
                   percentile_cont(0.99) WITHIN GROUP (ORDER BY latency_ms) AS p99,
                   count(*) AS checks
            FROM checks WHERE checked_at >= :since GROUP BY 1 ORDER BY 1
        """), {"step": step, "since": since})).all()
        total, successful, p95 = (await db.execute(select(
            func.count(Check.id), func.sum(cast(Check.success, Integer)),
            func.percentile_cont(.95).within_group(Check.latency_ms)
        ).where(Check.checked_at >= since))).one()
        failures = await db.scalar(select(func.count(LoginFailure.id)).where(LoginFailure.created_at >= since))
        sources = await db.scalar(select(func.count(func.distinct(LoginFailure.source_hash)))
                                  .where(LoginFailure.created_at >= since))
    result = {"window": window, "step_seconds": step,
        "summary": {"checks": total, "successes": int(successful or 0),
                    "p95": round(p95, 1) if p95 is not None else None},
        "security": {"failures": failures, "sources": sources},
        "series": [{"at": r.bucket.isoformat(), "p50": round(r.p50, 1), "p95": round(r.p95, 1),
                    "p99": round(r.p99, 1), "checks": r.checks} for r in series],
        "monitors": []}
    for m in monitors:
        s = by_id.get(m.id)
        result["monitors"].append({"id": m.id, "name": m.name, "url": m.url, "enabled": m.enabled,
            "state": m.state, "interval_seconds": m.interval_seconds, "count": s[1] if s else 0,
            "successes": int(s[2]) if s else 0,
            **{key: round(s[i], 1) if s else None for key, i in (("p50", 3), ("p95", 4), ("p99", 5))},
            "samples": recent.get(m.id, [])})
    try:
        await cache.set(key, json.dumps(result), ex=5)
    except RedisError:
        pass
    return result
