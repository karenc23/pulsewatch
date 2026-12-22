import asyncio
import logging
import uuid
from datetime import datetime, timedelta, timezone
from sqlalchemy import or_, select
from .config import WEBHOOK_FORMAT, WEBHOOK_URL
from .db import Alert, Check, Monitor, Session, init_db
from .probe import client, notify, probe

log = logging.getLogger("monitor.worker")
def now():
    return datetime.now(timezone.utc)

async def claim(limit=20):
    async with Session.begin() as db:
        rows = (await db.scalars(select(Monitor).where(
            Monitor.enabled.is_(True), Monitor.next_due <= now(),
            or_(Monitor.lease_until.is_(None), Monitor.lease_until < now())
        ).order_by(Monitor.next_due).limit(limit).with_for_update(skip_locked=True))).all()
        jobs = []
        for row in rows:
            token = str(uuid.uuid4())
            # Covers all configured attempts and backoff, with room for scheduling delay.
            row.lease_until = now() + timedelta(seconds=(row.timeout_seconds + 2) * (row.retries + 1) + 30)
            row.lease_token = token
            jobs.append((row.id, row.url, row.timeout_seconds, row.retries, token))
        return jobs

async def run_job(session, job):
    ident, url, timeout, retries, token = job
    result = await probe(session, url, timeout, retries)
    async with Session.begin() as db:
        row = await db.scalar(select(Monitor).where(Monitor.id == ident).with_for_update())
        if not row or row.lease_token != token or not row.enabled:
            return
        db.add(Check(monitor_id=ident, **result))
        bad = not result["success"] or result["latency_ms"] > row.latency_threshold_ms
        row.bad_streak = row.bad_streak + 1 if bad else 0
        if bad and row.bad_streak >= row.failure_threshold and row.state != "alert":
            row.state = "alert"
            db.add(Alert(monitor_id=ident, kind="firing", message=f"{row.name}: failure or latency threshold exceeded"))
        elif not bad:
            if row.state == "alert":
                db.add(Alert(monitor_id=ident, kind="recovery", message=f"{row.name}: recovered"))
            row.state = "healthy"
        elif row.state != "alert":
            row.state = "degraded"
        row.next_due = now() + timedelta(seconds=row.interval_seconds)
        row.lease_until = row.lease_token = None

async def deliver_one(session):
    if not WEBHOOK_URL:
        return
    # Row lock prevents two workers from sending the same notification concurrently.
    async with Session.begin() as db:
        alert = await db.scalar(select(Alert).where(
            Alert.delivered.is_(False), Alert.delivery_attempts < 5,
            Alert.next_delivery <= now()
        ).order_by(Alert.id).limit(1).with_for_update(skip_locked=True))
        if not alert:
            return
        try:
            payload = {
                "id": alert.id, "monitor_id": alert.monitor_id,
                "kind": alert.kind, "message": alert.message}
            if WEBHOOK_FORMAT == "discord":
                payload = {"content": f"[PulseWatch {alert.kind}] {alert.message} (event {alert.id})"}
            elif WEBHOOK_FORMAT == "slack":
                payload = {"text": f"[PulseWatch {alert.kind}] {alert.message} (event {alert.id})"}
            alert.delivered = await notify(session, WEBHOOK_URL, payload)
        except Exception as exc:
            log.warning("Webhook delivery failed: %s", type(exc).__name__)
        alert.delivery_attempts += 1
        alert.next_delivery = now() + timedelta(seconds=min(300, 2 ** alert.delivery_attempts))

async def main():
    await init_db()
    async with client() as session:
        while True:
            try:
                jobs = await claim()
                results = await asyncio.gather(*(run_job(session, job) for job in jobs), return_exceptions=True)
                for result in results:
                    if isinstance(result, Exception):
                        log.error("Check failed: %s", type(result).__name__)
                await deliver_one(session)
            except Exception:
                log.exception("Worker cycle failed")
            await asyncio.sleep(1)

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(main())
