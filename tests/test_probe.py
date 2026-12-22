import unittest
from unittest.mock import AsyncMock, patch
from app.probe import probe, validate_url
from app.security import source_hash

class FakeResponse:
    def __init__(self, status):
        self.status = status
    async def __aenter__(self):
        return self
    async def __aexit__(self, *args):
        return False

class FakeSession:
    def __init__(self, statuses):
        self.statuses = iter(statuses)
    def get(self, *args, **kwargs):
        return FakeResponse(next(self.statuses))

class ProbeTests(unittest.IsolatedAsyncioTestCase):
    async def test_retries_transient_status_then_succeeds(self):
        with patch("app.probe.asyncio.sleep", new_callable=AsyncMock) as sleep:
            result = await probe(FakeSession([503, 429, 200]), "https://example.com", 1, 2)
        self.assertTrue(result["success"])
        self.assertEqual(result["attempts"], 3)
        self.assertEqual([c.args[0] for c in sleep.await_args_list], [0.25, 0.5])

    async def test_does_not_retry_client_error(self):
        result = await probe(FakeSession([404]), "https://example.com", 1, 3)
        self.assertFalse(result["success"])
        self.assertEqual(result["attempts"], 1)

    def test_rejects_private_and_credential_urls(self):
        with patch("app.probe.ALLOW_PRIVATE", False):
            for url in ("http://127.0.0.1", "http://169.254.169.254", "https://user:pass@example.com"):
                with self.assertRaises(ValueError):
                    validate_url(url)

    def test_source_hash_is_keyed(self):
        self.assertEqual(source_hash("source", "key"), source_hash("source", "key"))
        self.assertNotEqual(source_hash("source", "key"), source_hash("source", "other"))
