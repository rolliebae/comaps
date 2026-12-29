import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from livefuel import api


class LiveFuelTest(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(api.app)
        self.addCleanup(self.client.close)
        for group in api.observations.values():
            group.clear()
        api.writes.clear()
        self.now = 1800000000
        clock = patch.object(api.time, "time", side_effect=lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)
        self.key = str(uuid4())

    def send(self, price=None, status="available", key=None, **extra):
        payload = dict(station_id=1, platform="android", route_stop_id="rosneft-50",
                       observed_at=api.stamp(self.now), general_status=status,
                       fuels=[dict(type="ai95", availability=status, price=price)])
        payload.update(extra)
        return self.client.post("/api/v1/reports", headers={"X-Device-Id": key or self.key}, json=payload)

    def ai95(self, sid=1):
        return self.client.get(f"/api/v1/stations/{sid}").json()["fuels"][0]

    def test_empty_and_registry(self):
        self.assertEqual(self.client.get("/healthz").json()["stations"], 3)
        records = self.client.get("/api/v1/stations").json()
        self.assertEqual([s["km"] for s in records], [711, 424, 108])
        self.assertIsNone(self.ai95()["price_median"])
        self.assertEqual(self.ai95()["status"], "unknown")
        self.assertEqual(self.client.get("/api/v1/stations/42").status_code, 404)
        self.assertEqual(self.client.get("/route.gpx").status_code, 200)
        self.assertEqual(self.client.get("/").status_code, 200)

    def test_nearby(self):
        url = "/api/v1/stations/nearby"
        self.assertEqual(self.client.get(url+"?lat=50.174728&lon=40.407089").json()[0]["id"], 1)
        self.assertFalse(self.client.get(url+"?lat=50&lon=40").json())
        self.assertEqual(self.client.get(url+"?lat=91&lon=0").status_code, 422)

    def test_reports_cross_platform(self):
        a = self.send(63.03, platform="ios")
        self.assertEqual(a.status_code, 201)
        self.assertNotIn(self.key, a.text)
        self.assertEqual(self.send("65.04", key=str(uuid4()), platform="web").status_code, 201)
        self.assertEqual(self.ai95()["price_median"], 64.04)
        self.assertEqual(self.ai95(2)["reports"], 0)

    def test_tie_is_unknown(self):
        self.send(65)
        self.send(status="unavailable", key=str(uuid4()))
        self.assertEqual(self.ai95()["status"], "unknown")
        self.assertIsNone(self.ai95()["price_median"])
        self.send(status="unavailable", key=str(uuid4()))
        self.assertEqual(self.ai95()["status"], "unavailable")

    def test_replace_and_expire(self):
        self.send(65)
        self.assertEqual(self.send(64).status_code, 429)
        self.now += 60
        self.assertEqual(self.send(status="queue").status_code, 201)
        self.assertEqual(self.ai95()["reports"], 1)
        self.assertEqual(self.ai95()["status"], "queue")
        self.assertIsNone(self.ai95()["price_median"])
        self.now += 3600
        self.assertEqual(self.ai95()["status"], "unknown")

    def test_unpriced_report_does_not_refresh_price(self):
        self.send(65)
        self.now += 60
        self.send(key=str(uuid4()))
        self.assertNotEqual(self.ai95()["price_at"], self.ai95()["last_report_at"])
        self.now += 3540
        self.assertIsNone(self.ai95()["price_median"])
        self.assertEqual(self.ai95()["status"], "available")

    def test_validation(self):
        for price in (-1, 0, 1000, 10.001, "NaN", "Infinity"):
            self.assertEqual(self.send(price).status_code, 422)
        self.assertEqual(self.send(60, "unavailable").status_code, 422)
        self.assertEqual(self.send(location_proof={"lat": 0}).status_code, 422)
        self.assertEqual(self.send(status="random").status_code, 422)
        self.assertEqual(self.send(station_id=2).status_code, 404)
        self.assertEqual(self.send(key="bad").status_code, 422)
        self.assertEqual(self.send(observed_at=api.stamp(self.now - 301)).status_code, 422)
        self.assertEqual(self.send(observed_at=api.stamp(self.now + 31)).status_code, 422)
        self.assertEqual(self.send(fuels=[]).status_code, 422)
        self.assertEqual(self.send(data="a"*2100).status_code, 413)

    def test_offline_route_excludes_reports(self):
        before = self.client.get("/stops.json").json()
        self.assertEqual(len(before), 3)
        self.assertTrue(all("fuels" not in row for row in before))
        self.assertEqual(self.send(64.90).status_code, 201)
        self.assertEqual(self.client.get("/stops.json").json(), before)
        self.assertEqual(self.client.get("/api/v1/stations").headers["Cache-Control"], "no-store")
        worker = self.client.get("/sw.js")
        self.assertEqual(worker.status_code, 200)
        self.assertIn("javascript", worker.headers["content-type"])
        self.assertNotIn("/api/", worker.text)
        self.assertIn("/stops.json", worker.text)
        manifest = self.client.get("/web/app.webmanifest").json()
        self.assertEqual(manifest["display"], "standalone")
        for path in ["/web/icon-180.png"] + [icon["src"] for icon in manifest["icons"]]:
            self.assertEqual(self.client.get(path).headers["content-type"], "image/png")

    def test_expiring_majority_and_price_range(self):
        started = self.now
        self.send(63.03)
        self.now += 60
        self.send(65.04, key=str(uuid4()))
        self.now += 60
        self.send(status="unavailable", key=str(uuid4()))
        row = self.ai95()
        self.assertEqual((row["reports"], row["supporting_reports"], row["price_reports"]), (3, 2, 2))
        self.assertEqual((row["price_min"], row["price_median"], row["price_max"]), (63.03, 64.04, 65.04))
        self.assertEqual(row["valid_until"], api.stamp(started + 3600))
        self.now = started + 3600
        tie = self.ai95()
        self.assertEqual((tie["status"], tie["reports"], tie["supporting_reports"]), ("unknown", 2, 0))
        self.assertEqual(tie["price_reports"], 0)
        for key in ["price_min", "price_median", "price_max", "price_at", "last_report_at"]:
            self.assertIsNone(tie[key])
        self.assertEqual(tie["valid_until"], api.stamp(self.now + 60))
        self.now += 60
        self.assertEqual(self.ai95()["status"], "unavailable")
        self.now += 60
        self.assertIsNone(self.ai95()["valid_until"])

    def test_expiring_price_without_status_change(self):
        self.send(60)
        self.now += 90
        self.send(68, key=str(uuid4()))
        self.assertEqual(self.ai95()["price_median"], 64)
        self.now += 3510
        row = self.ai95()
        self.assertEqual((row["price_min"], row["price_median"], row["price_max"]), (68, 68, 68))
        self.assertEqual(row["price_reports"], 1)

    def test_rate_limit_and_time_order(self):
        self.assertEqual(self.send(63).status_code, 201)
        self.now += 30
        for offset in (-30, -40):
            result = self.send(61, observed_at=api.stamp(self.now + offset))
            self.assertEqual(result.status_code, 429)
            self.assertIn("Retry-After", result.headers)
        self.assertEqual(self.ai95()["price_median"], 63)
        self.assertEqual(self.send(64, observed_at=api.stamp(self.now + 29)).status_code, 201)
        self.assertEqual(self.ai95()["last_report_at"], api.stamp(self.now))

    def test_web_permissions_and_validation(self):
        for price in ["+12", "1e2", " 61.00", "64,01", "64.001", True]:
            self.assertEqual(self.send(price).status_code, 422)
        self.client.headers["Sec-Fetch-Site"] = "cross-site"
        self.assertEqual(self.send(64).status_code, 403)
        self.assertEqual(self.ai95()["reports"], 0)
        self.assertIn("geolocation=()", self.client.get("/").headers["Permissions-Policy"])
