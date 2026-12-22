"""Generate explicitly synthetic history in an isolated benchmark stack."""
import asyncio
import json
import os
from sqlalchemy import text
from app.db import Session, engine

async def main():
    if os.getenv("BENCHMARK_SEED_ALLOWED") != "true":
        raise SystemExit("Benchmark seeding is disabled")
    async with Session.begin() as db:
        await db.execute(text("""
            INSERT INTO checks (monitor_id, checked_at, latency_ms, status_code, success, attempts, error)
            SELECT m.id, now() - make_interval(mins => n),
                   20 + mod(m.id * 17 + n * 13, 80),
                   CASE WHEN mod(m.id * 31 + n, 101) = 0 THEN 503 ELSE 200 END,
                   mod(m.id * 31 + n, 101) <> 0, 1,
                   CASE WHEN mod(m.id * 31 + n, 101) = 0 THEN 'Synthetic benchmark failure' ELSE NULL END
            FROM monitors m CROSS JOIN generate_series(5, 1440) AS n
            WHERE m.url LIKE 'http://demo:8001/mock/%'
              AND NOT EXISTS (SELECT 1 FROM checks c WHERE c.monitor_id = m.id
                              AND c.checked_at < now() - interval '1 hour')
        """))
        inserted = await db.scalar(text("SELECT count(*) FROM checks WHERE checked_at < now() - interval '1 hour'"))
    async with engine.begin() as conn:
        await conn.execute(text("ANALYZE checks"))
    print(json.dumps({"historical_checks_older_than_one_hour": inserted}))
    await engine.dispose()

if __name__ == "__main__":
    asyncio.run(main())
