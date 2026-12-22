import asyncio
from fastapi import FastAPI, HTTPException

app = FastAPI(title="Demo monitored API")

@app.get("/healthy")
async def healthy():
    return {"ok": True}

@app.get("/slow")
async def slow():
    await asyncio.sleep(1.5)
    return {"ok": True}

@app.get("/failing")
async def failing():
    raise HTTPException(503, "Simulated outage")
