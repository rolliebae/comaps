"""Public directory and transient driver reports are separate datasets."""
import gzip
import json
import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from livefuel import api, catalog


class DirectoryTest(unittest.TestCase):
    def setUp(self):
        self.http = TestClient(api.app)
        self.addCleanup(self.http.close)
        api.writes.clear()
        for bucket in api.observations.values():
            bucket.clear()

    def test_snapshot(self):
        data = self.http.get("/ru.json")
        self.assertEqual(data.headers["content-encoding"], "gzip")
        self.assertEqual(self.http.get("/ru.json", headers={"Accept-Encoding": "identity"}).content, data.content)
        directory = data.json()
        self.assertEqual(directory["license"], "ODbL 1.0")
        rows = directory["rows"]
        self.assertEqual(len(rows), len(catalog.POINTS))
        self.assertGreater(len(rows), 15000)
        self.assertEqual(len(rows) + 3, self.http.get("/healthz").json()["catalog_stations"])
        self.assertTrue({"Калининград", "Москва", "Казань", "Иркутск", "Владивосток"} <= {r["town"] for r in rows})
        self.assertFalse(any("fuels" in r or "price" in r for r in rows))
        self.assertIn("w363225692", {r["osm"] for r in rows})  # 280 across the road stays distinct
        self.assertTrue({"w363112016", "n7804230785", "n392895296"}.isdisjoint(r["osm"] for r in rows))

    def test_lookup_and_expiration(self):
        # Use a large identifier to catch any silent 32-bit conversion.
        sid = max(catalog.POINTS)
        entry = catalog.POINTS[sid]
        near = self.http.get("/api/v1/stations/nearby", params={
            "lat": entry["lat"], "lon": entry["lon"], "limit": 3})
        self.assertIn(sid, [r["id"] for r in near.json()])
        url = f"/api/v1/stations/{sid}"
        row = self.http.get(url).json()
        self.assertEqual(row["route_stop_id"], entry["route_stop_id"])
        self.assertTrue(all(f["status"] == "unknown" for f in row["fuels"]))
        now = 1800000000
        body = dict(station_id=sid, route_stop_id=row["route_stop_id"], platform="web",
                    observed_at=api.stamp(now), general_status="available",
                    fuels=[dict(type="ai92", availability="available", price=65.55)])
        headers = {"X-Device-Id": str(uuid4())}
        with patch.object(api.time, "time", side_effect=lambda: now):
            self.assertEqual(self.http.post("/api/v1/reports", headers=headers,
                                            json=body | {"route_stop_id": "rosneft-50"}).status_code, 404)
            self.assertEqual(self.http.post("/api/v1/reports", headers=headers, json=body).status_code, 201)
            reports = self.http.get("/api/v1/activity")
            self.assertNotIn(headers["X-Device-Id"], reports.text)
            self.assertEqual(reports.headers["Cache-Control"], "no-store")
            self.assertEqual(list(reports.json()), [str(sid)])
            self.assertEqual(reports.json()[str(sid)][0]["price_median"], 65.55)
            self.assertEqual(self.http.get(url).json()["fuels"][0]["status"], "unknown")
            now += api.WINDOW
            self.assertEqual(self.http.get("/api/v1/activity").json(), {})
            self.assertNotIn((sid, "ai92"), api.observations)

    def test_directory_route_identity(self):
        stops = self.http.get("/stops.json").json()
        for stop in stops:
            sid, code = stop["id"], stop["route_stop_id"]
            self.assertEqual(api.STATIONS[sid]["route_stop_id"], code)
            self.assertNotIn("fuels", stop)
            pump = stop["pump"]
            near = self.http.get("/api/v1/stations/nearby", params={
                "lat": pump["lat"], "lon": pump["lon"], "radius_km": 0.001}).json()
            self.assertEqual(near[0]["id"], sid)
            body = dict(station_id=sid, route_stop_id=code, platform="web",
                        observed_at=api.stamp(api.time.time()), general_status="available",
                        fuels=[dict(type="ai95", availability="available", price=60 + sid)])
            self.assertEqual(self.http.post("/api/v1/reports", headers={"X-Device-Id": str(uuid4())},
                                            json=body).status_code, 201)
        after = self.http.get("/api/v1/stations").json()
        self.assertEqual([x["fuels"][0]["price_median"] for x in after], [61, 62, 63])
        self.assertEqual(stops, self.http.get("/stops.json").json())
        self.assertIn("ai95", stops[0]["grades"])
        self.assertIn("diesel", stops[1]["grades"])

    def test_separate_pumps(self):
        for lat, lon, key in [(50.175651, 40.4045055, "rosneft-50"),
                              (52.3761057, 38.8942488, "rosneft-281"),
                              (52.3752456, 38.8938814, "osm-w363225692")]:
            result = self.http.get("/api/v1/stations/nearby", params={"lat": lat, "lon": lon})
            self.assertEqual(result.json()[0]["route_stop_id"], key)

    def test_indexed_stations(self):
        with gzip.open(catalog.FILE, "rt", encoding="utf-8") as src:
            rows = json.load(src)["rows"]
        for row in rows[::211]:
            self.assertIn(row["id"], dict(catalog.candidates(row["lat"], row["lon"])))
            self.assertEqual("osm-" + row["osm"], catalog.POINTS[row["id"]]["route_stop_id"])
