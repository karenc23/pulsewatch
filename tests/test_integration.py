import asyncio
import os
import unittest
import uuid
import httpx

@unittest.skipUnless(os.getenv("TEST_BASE_URL"), "Set TEST_BASE_URL for Compose integration tests")
class IntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.client = httpx.AsyncClient(base_url=os.environ["TEST_BASE_URL"], timeout=15, trust_env=False)
        response = await self.client.post("/api/monitors", json={
            "name": "CI " + str(uuid.uuid4()), "url": "http://demo:8001/healthy",
            "interval_seconds": 5, "retries": 0})
        response.raise_for_status()
        self.ident = response.json()["id"]

    async def asyncTearDown(self):
        await self.client.delete(f"/api/monitors/{self.ident}")
        await self.client.aclose()

    async def test_worker_records_check_and_dashboard(self):
        for _ in range(30):
            response = await self.client.get(f"/api/monitors/{self.ident}/checks")
            response.raise_for_status()
            if response.json():
                break
            await asyncio.sleep(1)
        else:
            self.fail("Worker did not record a check")
        self.assertTrue(response.json()[0]["success"])
        dashboard = (await self.client.get("/api/dashboard")).json()
        # Dashboard cache can lag the new monitor for up to four seconds.
        if not any(m["id"] == self.ident for m in dashboard["monitors"]):
            await asyncio.sleep(5)
            dashboard = (await self.client.get("/api/dashboard")).json()
        self.assertTrue(any(m["id"] == self.ident for m in dashboard["monitors"]))

    async def test_security_alert_threshold_and_cooldown(self):
        event = {"monitor_id": self.ident, "source": str(uuid.uuid4())}
        path = "/api/security/login-failures"
        self.assertEqual((await self.client.post(path, json=event)).status_code, 403)
        headers = {"X-Event-Token": os.environ["SECURITY_EVENT_TOKEN"]}
        results = await asyncio.gather(*(self.client.post(path, json=event, headers=headers) for _ in range(6)))
        for response in results:
            response.raise_for_status()
        self.assertEqual(sum(r.json()["alert_fired"] for r in results), 1)
        alerts = (await self.client.get("/api/alerts?limit=200")).json()
        self.assertEqual(sum(a["monitor_id"] == self.ident and a["kind"] == "security" for a in alerts), 1)
