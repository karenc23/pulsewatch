import hashlib
import hmac
from datetime import datetime, timedelta, timezone
from sqlalchemy import func, select
from .config import SECURITY_EVENT_TOKEN
from .db import Alert, LoginFailure, Monitor, SecurityIncident, Session

WINDOW_SECONDS = 60
FAILURE_LIMIT = 5
COOLDOWN_SECONDS = 60

def source_hash(source: str, token: str) -> str:
    return hmac.new(token.encode(), source.encode(), hashlib.sha256).hexdigest()

async def record_failure(monitor_id: int, source: str):
    stamp = datetime.now(timezone.utc)
    digest = source_hash(source, SECURITY_EVENT_TOKEN)
    async with Session.begin() as db:
        # Serialize events for this monitor so concurrent failures cannot duplicate alerts.
        monitor = await db.scalar(select(Monitor).where(Monitor.id == monitor_id).with_for_update())
        if not monitor:
            return None
        db.add(LoginFailure(monitor_id=monitor_id, source_hash=digest, created_at=stamp))
        await db.flush()
        count = await db.scalar(select(func.count()).select_from(LoginFailure).where(
            LoginFailure.monitor_id == monitor_id, LoginFailure.source_hash == digest,
            LoginFailure.created_at >= stamp - timedelta(seconds=WINDOW_SECONDS)))
        incident = await db.scalar(select(SecurityIncident).where(
            SecurityIncident.monitor_id == monitor_id, SecurityIncident.source_hash == digest))
        fired = count >= FAILURE_LIMIT and (
            incident is None or incident.last_alert_at <= stamp - timedelta(seconds=COOLDOWN_SECONDS))
        if fired:
            if incident:
                incident.last_alert_at = stamp
            else:
                db.add(SecurityIncident(monitor_id=monitor_id, source_hash=digest, last_alert_at=stamp))
            db.add(Alert(monitor_id=monitor_id, kind="security",
                         message=f"{monitor.name}: {count} failed logins within {WINDOW_SECONDS}s"))
        return {"count": count, "alert_fired": fired}
