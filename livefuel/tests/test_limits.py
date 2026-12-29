"""Registry and storage boundaries for the integrated, single-worker M-4 service."""
import json
from pathlib import Path
import runpy
import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from livefuel import api


class RouteLimits(unittest.TestCase):
    def test_bad_plan_cannot_start(self):
        for stops in ([], api.REGISTRY[::-1], [api.REGISTRY[0], api.REGISTRY[0]],
                      [api.REGISTRY[0], api.REGISTRY[1] | {"livefuel_id": 1}],
                      [api.REGISTRY[0], api.REGISTRY[1] | {"route_stop_id": "rosneft-50"}]):
            fixture = json.dumps({"fuel_stops": stops})
            with patch.object(Path, "read_text", return_value=fixture):
                with self.assertRaisesRegex(ValueError, "M-4 stops"):
                    runpy.run_path(api.__file__, run_name="__registry_test__")

    def test_full_bucket_allows_replacement_and_reclaims_expired_slots(self):
        api.writes.clear()
        bucket = api.observations[1, "ai95"]
        bucket.clear()
        self.addCleanup(api.writes.clear)
        self.addCleanup(bucket.clear)
        now = 1_800_000_000
        first, second = str(uuid4()), str(uuid4())
        with (TestClient(api.app) as client, patch.object(api, "MAX_REPORTS", 1),
              patch.object(api.time, "time", side_effect=lambda: now)):
            def send(key):
                body = dict(platform="android", station_id=1, route_stop_id="rosneft-50",
                            observed_at=api.stamp(now), general_status="available",
                            fuels=[dict(type="ai95", availability="available")])
                return client.post("/api/v1/reports", headers={"X-Device-Id": key}, json=body)
            self.assertEqual(send(first).status_code, 201)
            now += 60
            self.assertEqual(send(second).status_code, 429)
            self.assertEqual(send(first).status_code, 201)
            now += api.WINDOW
            self.assertEqual(send(second).status_code, 201)
            self.assertEqual(len(bucket), 1)
