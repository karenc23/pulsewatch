import json
import hmac
from pathlib import Path
from typing import Literal
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from fastapi import FastAPI, Header, HTTPException, Query, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, field_validator
from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy import Integer, cast, delete, func, select, text
from sqlalchemy.orm import aliased
from .config import REDIS_URL, SECURITY_EVENT_TOKEN, INSIGHTS_BENCHMARK_MODE
from .db import Alert, Check, Monitor, Session, engine, init_db
from .probe import validate_url
from .security import record_failure
from .insights import router as insights_router
from .db_timing import query_times

cache = Redis.from_url(REDIS_URL, decode_responses=True)

@asynccontextmanager
async def lifespan(app):
    await init_db()
    yield
    await cache.aclose()
    await engine.dispose()

app = FastAPI(title="PulseWatch", version="1.0.0", lifespan=lifespan)
app.state.cache = cache
app.include_router(insights_router)

if INSIGHTS_BENCHMARK_MODE:
    @app.middleware("http")
    async def measure_insights_queries(request, call_next):
        if request.url.path != "/api/insights":
            return await call_next(request)
        times = []
        token = query_times.set(times)
        try:
            response = await call_next(request)
            response.headers["Server-Timing"] = f"postgres;dur={sum(times):.2f}"
            response.headers["X-Postgres-Query-Ms"] = ",".join(f"{t:.2f}" for t in times)
            return response
        finally:
            query_times.reset(token)

class MonitorCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    url: str = Field(max_length=2048)
    interval_seconds: int = Field(default=30, ge=5, le=86400)
    timeout_seconds: int = Field(default=5, ge=1, le=30)
    retries: int = Field(default=1, ge=0, le=3)
    latency_threshold_ms: int = Field(default=1000, ge=50, le=120000)
    failure_threshold: int = Field(default=3, ge=1, le=20)

    @field_validator("url")
    @classmethod
    def valid_url(cls, value):
        validate_url(value)
        return value

class MonitorView(MonitorCreate):
    model_config = ConfigDict(from_attributes=True)
    id: int
    enabled: bool
    state: str
    created_at: datetime

class EnabledUpdate(BaseModel):
    enabled: bool

class LoginFailureEvent(BaseModel):
    monitor_id: int = Field(gt=0)
    source: str = Field(min_length=1, max_length=200)

@app.post("/api/security/login-failures", status_code=201)
async def login_failure(body: LoginFailureEvent, x_event_token: str = Header(default="")):
    if not SECURITY_EVENT_TOKEN or not hmac.compare_digest(x_event_token, SECURITY_EVENT_TOKEN):
        raise HTTPException(403, "Invalid event token")
    result = await record_failure(body.monitor_id, body.source)
    if result is None:
        raise HTTPException(404, "Monitor not found")
    return result

async def invalidate():
    try:
        await cache.delete("dashboard", "insights:1h", "insights:6h", "insights:24h")
    except RedisError:
        pass

@app.get("/health")
async def health():
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        await cache.ping()
    except Exception:
        raise HTTPException(503, "Dependency unavailable")
    return {"status": "ok"}

@app.post("/api/monitors", response_model=MonitorView, status_code=201)
async def create_monitor(body: MonitorCreate):
    async with Session.begin() as db:
        row = Monitor(**body.model_dump())
        db.add(row)
        await db.flush()
        await db.refresh(row)
    await invalidate()
    return row

@app.get("/api/monitors", response_model=list[MonitorView])
async def list_monitors():
    async with Session() as db:
        return (await db.scalars(select(Monitor).order_by(Monitor.id))).all()

@app.patch("/api/monitors/{ident}", response_model=MonitorView)
async def update_monitor(ident: int, body: EnabledUpdate):
    async with Session.begin() as db:
        row = await db.get(Monitor, ident, with_for_update=True)
        if not row:
            raise HTTPException(404, "Monitor not found")
        row.enabled = body.enabled
        row.lease_token = row.lease_until = None
        row.state = "unknown"
        row.bad_streak = 0
        row.next_due = datetime.now(timezone.utc)
        await db.flush()
        await db.refresh(row)
    await invalidate()
    return row

@app.delete("/api/monitors/{ident}", status_code=204)
async def delete_monitor(ident: int):
    async with Session.begin() as db:
        result = await db.execute(delete(Monitor).where(Monitor.id == ident))
        if not result.rowcount:
            raise HTTPException(404, "Monitor not found")
    await invalidate()
    return Response(status_code=204)

@app.get("/api/monitors/{ident}/checks")
async def checks(ident: int, limit: int = Query(100, ge=1, le=1000)):
    async with Session() as db:
        if not await db.get(Monitor, ident):
            raise HTTPException(404, "Monitor not found")
        rows = (await db.scalars(select(Check).where(Check.monitor_id == ident)
                                .order_by(Check.checked_at.desc(), Check.id.desc()).limit(limit))).all()
        return [{"id": r.id, "checked_at": r.checked_at, "latency_ms": r.latency_ms,
                 "status_code": r.status_code, "success": r.success,
                 "attempts": r.attempts, "error": r.error} for r in rows]

@app.get("/api/alerts")
async def alerts(limit: int = Query(50, ge=1, le=200),
                 kind: Literal["firing", "recovery", "security"] | None = None):
    async with Session() as db:
        recovery = aliased(Alert)
        resolved = select(func.min(recovery.created_at)).where(
            recovery.monitor_id == Alert.monitor_id, recovery.kind == "recovery",
            recovery.id > Alert.id).correlate(Alert).scalar_subquery()
        query = select(Alert, Monitor.name, Monitor.enabled, Monitor.state, resolved).join(Monitor, Monitor.id == Alert.monitor_id)
        if kind:
            query = query.where(Alert.kind == kind)
        rows = (await db.execute(query.order_by(Alert.id.desc()).limit(limit))).all()
        return [{"id": r.id, "monitor_id": r.monitor_id, "monitor_name": name, "monitor_enabled": enabled,
                 "monitor_state": state, "kind": r.kind,
                 "message": r.message, "created_at": r.created_at,
                 "resolved_at": resolved_at if r.kind == "firing" else None,
                 "delivered": r.delivered, "delivery_attempts": r.delivery_attempts}
                for r, name, enabled, state, resolved_at in rows]

@app.get("/api/benchmark")
async def benchmark():
    return json.loads(Path("reports/sustained-load.json").read_text())

@app.get("/api/dashboard")
async def dashboard():
    try:
        hit = await cache.get("dashboard")
        if hit:
            return json.loads(hit)
    except RedisError:
        pass
    since = datetime.now(timezone.utc) - timedelta(hours=1)
    async with Session() as db:
        monitors = (await db.scalars(select(Monitor).order_by(Monitor.id))).all()
        stats = (await db.execute(select(
            Check.monitor_id, func.count(Check.id),
            func.sum(cast(Check.success, Integer)),
            func.percentile_cont(0.5).within_group(Check.latency_ms),
            func.percentile_cont(0.95).within_group(Check.latency_ms),
            func.percentile_cont(0.99).within_group(Check.latency_ms)
        ).where(Check.checked_at >= since).group_by(Check.monitor_id))).all()
        by_id = {r[0]: r for r in stats}
        data = []
        for m in monitors:
            s = by_id.get(m.id)
            data.append({"id": m.id, "name": m.name, "url": m.url, "enabled": m.enabled,
                         "state": m.state, "count": s[1] if s else 0,
                         "successes": int(s[2]) if s else 0,
                         "p50": round(s[3], 1) if s else None,
                         "p95": round(s[4], 1) if s else None,
                         "p99": round(s[5], 1) if s else None})
    payload = {"window": "1h", "monitors": data}
    try:
        await cache.set("dashboard", json.dumps(payload), ex=4)
    except RedisError:
        pass
    return payload

app.mount("/", StaticFiles(directory="app/static", html=True), name="dashboard-ui")
