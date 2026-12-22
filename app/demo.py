import asyncio
import hmac
import logging
import os
import httpx
from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field, SecretStr

app = FastAPI(title="Demo monitored API")
log = logging.getLogger(__name__)

@app.get("/healthy")
async def healthy():
    return {"ok": True}

@app.get("/mock/{ident}")
async def mock_endpoint(ident: int):
    if not 1 <= ident <= 1000:
        raise HTTPException(404, "Unknown mock endpoint")
    await asyncio.sleep((ident % 5) * 0.005)
    return {"ok": True, "endpoint": ident}

@app.get("/slow")
async def slow():
    await asyncio.sleep(1.5)
    return {"ok": True}

@app.get("/failing")
async def failing():
    raise HTTPException(503, "Simulated outage")

@app.get("/login/health")
async def login_health():
    return {"ok": True}

class DemoLogin(BaseModel):
    username: str = Field(max_length=100)
    password: SecretStr

@app.post("/login")
async def login(body: DemoLogin, request: Request):
    # These public credentials belong only to the sample app.
    if hmac.compare_digest(body.username, "demo") and hmac.compare_digest(body.password.get_secret_value(), "demo"):
        return {"ok": True}
    token = os.getenv("SECURITY_EVENT_TOKEN", "")
    if token:
        try:
            async with httpx.AsyncClient(timeout=5, trust_env=False) as client:
                monitors = (await client.get("http://api:8000/api/monitors")).raise_for_status().json()
                target = os.getenv("DEMO_MONITOR_URL", "http://demo:8001/login/health")
                monitor = next(m for m in monitors if m["url"] == target)
                response = await client.post("http://api:8000/api/security/login-failures",
                    headers={"X-Event-Token": token},
                    json={"monitor_id": monitor["id"], "source": request.client.host})
                response.raise_for_status()
        except (httpx.HTTPError, StopIteration):
            log.warning("Could not record sample login failure")
    raise HTTPException(401, "Invalid credentials")
