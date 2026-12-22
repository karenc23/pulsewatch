import os

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql+asyncpg://monitor:monitor_dev@localhost:5432/monitor")
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
ALLOW_PRIVATE = os.getenv("ALLOW_PRIVATE_TARGETS", "false").lower() == "true"
WEBHOOK_URL = os.getenv("ALERT_WEBHOOK_URL", "").strip()
SECURITY_EVENT_TOKEN = os.getenv("SECURITY_EVENT_TOKEN", "").strip()
WEBHOOK_FORMAT = os.getenv("WEBHOOK_FORMAT", "generic").lower()
INSIGHTS_BENCHMARK_MODE = os.getenv("INSIGHTS_BENCHMARK_MODE", "false").lower() == "true"
