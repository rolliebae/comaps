"""Cross-check the route, client bindings and reports without contacting the public service."""
from pathlib import Path
import re
import unittest
from unittest.mock import patch
from uuid import uuid4
import xml.etree.ElementTree as ET

from fastapi.testclient import TestClient

from livefuel import api


ROOT = Path(__file__).resolve().parents[2]
ANDROID = ROOT / "android/app/src/main"
IOS = ROOT / "iphone/Maps"
JAVA = ANDROID / "java/app/organicmaps/livefuel"
SWIFT = IOS / "UI/PlacePage/Components"


class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.http = TestClient(api.app)
        self.addCleanup(self.http.close)
        for group in api.observations.values():
            group.clear()
        api.writes.clear()

    def test_route(self):
        doc = ET.fromstring(self.http.get("/route.gpx").content)
        self.assertEqual(doc.attrib["version"], "1.1")
        marks = doc.findall("{*}wpt")
        legs = doc.findall(".//{*}rtept")
        self.assertEqual(len(marks), 5)
        self.assertEqual([m.attrib for m in marks], [m.attrib for m in legs])
        for mark, stop in zip(marks[1:4], api.REGISTRY, strict=True):
            self.assertEqual([float(mark.get(a)) for a in ("lat", "lon")], [stop["lat"], stop["lon"]])
            self.assertIn(stop["rosneft"]["station_id_label"], mark.findtext("{*}name"))
            self.assertIn(stop["gdebenz"]["primary_url"], [a.get("href") for a in mark.findall("{*}link")])

    def test_clients(self):
        java = (JAVA / "FuelStationSourceBinding.java").read_text(encoding="utf-8")
        swift = (SWIFT / "LiveFuel.swift").read_text(encoding="utf-8")
        for stop in api.REGISTRY:
            label = stop["rosneft"]["station_id_label"]
            sid, km, route = stop["livefuel_id"], stop["m4_km"], stop["route_stop_id"]
            lat, lon = stop["lat"], stop["lon"]
            self.assertIn(f'{sid}, {km}, "{route}", "{label}", {lat:.6f}, {lon:.6f},', " ".join(java.split()))
            self.assertIn(f'id: {sid}, routeID: "{route}", km: {km}, label: "{label}", '
                          f'latitude: {lat:.6f}, longitude: {lon:.6f},', " ".join(swift.split()))
            url = stop["gdebenz"]["primary_url"]
            self.assertIn(url, java)
            self.assertIn(url.split(".ru/")[1], swift)
        host = "https://comaps-livefuel-m4.onrender.com"
        self.assertIn(host, swift)
        self.assertIn(host, (JAVA / "LiveFuelClient.java").read_text(encoding="utf-8"))

    def test_localizations(self):
        view = (JAVA / "LiveFuelCardView.java").read_text(encoding="utf-8")
        for suffix, lang in [("", "en"), ("-ru", "ru")]:
            xml = ET.parse(ANDROID / f"res/values{suffix}/livefuel_strings.xml")
            terms = {x.get("name") for x in xml.findall("string")}
            self.assertEqual(len(terms), len(xml.findall("string")))
            strings = (IOS / f"LocalizedStrings/{lang}.lproj/Localizable.strings").read_text(encoding="utf-8")
            self.assertEqual(terms, set(re.findall(r'^"(livefuel_\w+)" =', strings, re.M)))
            self.assertFalse(set(re.findall(r"R\.string\.(livefuel_\w+)", view)) - terms)
        layout = (ANDROID / "res/layout/livefuel_card_view.xml").read_text(encoding="utf-8")
        self.assertEqual(set(re.findall(r"@\+id/(livefuel_\w+)", layout)),
                         set(re.findall(r"R\.id\.(livefuel_\w+)", view)))

    def test_web(self):
        records = self.http.get("/api/v1/stations")
        self.assertEqual(records.headers["Cache-Control"], "no-store")
        self.assertEqual(len(records.json()), 3)
        for record in records.json():
            self.assertEqual([x["code"] for x in record["fuels"]], ["ai95", "ai92", "diesel"])
            self.assertTrue(all(x["status"] == "unknown" for x in record["fuels"]))
        for file in ("style.css", "stations.js"):
            self.assertEqual(self.http.get("/web/" + file).status_code, 200)

    def test_all_station_grade_status_combinations(self):
        now = 1_800_000_000
        with patch.object(api.time, "time", side_effect=lambda: now):
            for sid, stop in api.STATIONS.items():
                for code in api.FUELS:
                    key = str(uuid4())
                    for status in ("available", "limited", "low", "queue", "unavailable"):
                        now += 31
                        grade = dict(type=code, availability=status)
                        if status != "unavailable":
                            grade["price"] = 60.10
                        body = dict(station_id=sid, route_stop_id=stop["route_stop_id"], fuels=[grade],
                                    general_status=status, platform=["web", "android", "ios"][sid - 1],
                                    observed_at=api.stamp(now))
                        response = self.http.post("/api/v1/reports", json=body, headers={"X-Device-Id": key})
                        self.assertEqual(response.status_code, 201)
                        result = next(f for f in response.json()["station"]["fuels"] if f["code"] == code)
                        self.assertEqual((result["reports"], result["status"]), (1, status))
                        self.assertEqual(result["price_median"], grade.get("price"))
                        self.assertNotIn(key, response.text)

    def test_reject_invalid(self):
        headers = {"X-Device-Id": str(uuid4())}
        body = dict(fuels=[dict(type="ai95", availability="available")], station_id=1,
                    route_stop_id="rosneft-50", platform="ios", general_status="available",
                    observed_at=api.stamp(api.time.time()))
        for extra in [{"station_id": True}, {"route_stop_id": "rosneft-281"}, {"general_status": "low"},
                      {"platform": "unknown"}, {"observed_at": "yesterday"}, {"fuels": body["fuels"] * 2},
                      {"gps": {"lat": 1, "lon": 1}}]:
            response = self.http.post("/api/v1/reports", json=body | extra, headers=headers)
            self.assertIn(response.status_code, (404, 422))
        self.assertEqual(self.http.post("/api/v1/reports", content="bad", headers=headers).status_code, 415)
        self.assertEqual(self.http.post("/api/v1/reports", json=body).status_code, 422)
