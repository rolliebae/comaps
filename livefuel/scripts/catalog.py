"""Generate a small static directory. Source: a single Overpass JSON export (ODbL 1.0)."""
from collections import defaultdict
import gzip
import json
from math import cos, floor, hypot, radians
from pathlib import Path
import sys

QUERY = """[out:json][timeout:180];
area["ISO3166-1"="RU"][admin_level=2]->.ru;
(nwr[amenity=fuel](area.ru);node[place~"^(city|town)$"](area.ru););
out center;"""
TYPES = {"node": 0, "way": 1, "relation": 2}
FUEL_TAGS = {"octane_95": "ai95", "octane_92": "ai92", "diesel": "diesel"}
# Only suppress reviewed duplicates. Never combine two stations on opposite sides by distance.
ROUTE = {"n392895296": (50.175651, 40.4045055, "50", "rosneft-50"),
         "w363112016": (52.3761057, 38.8942488, "281", "rosneft-281"),
         "n7804230785": (54.850535, 38.0397359, None, "rosneft-mj247")}


def label(value):
    return " ".join(value.split())[:100]


def vicinity(towns, lat, lon):
    # A town point is a search hint, not an administrative boundary.
    scale = cos(radians(lat))
    candidates = ((hypot(y - lat, (x - lon) * scale) * 111.2, name)
                  for i in range(floor(lat) - 1, floor(lat) + 2)
                  for j in range(floor(lon) - 3, floor(lon) + 4)
                  for y, x, name in towns.get((i, j), ()))
    km, name = min(candidates, default=(100, ""))
    return name if km <= 60 else ""


def build(data):
    if data.get("remark"):
        raise ValueError("Incomplete OSM response")
    towns = defaultdict(list)
    for row in data["elements"]:
        tags = row["tags"]
        if tags.get("place") in ("city", "town") and row["type"] == "node":
            name = label(tags.get("name:ru") or tags.get("name", ""))
            if name:
                lat, lon = row["lat"], row["lon"]
                towns[floor(lat), floor(lon)].append((lat, lon, name))

    records = {}
    mapped = {}
    for row in data["elements"]:
        tags = row["tags"]
        if tags.get("amenity") != "fuel" or tags.get("access", "yes") not in {"yes", "permissive", "customers"}:
            continue
        if any(tags.get(k) == "yes" for k in ("disused", "abandoned", "construction")):
            continue
        kind, oid = row["type"], row["id"]
        osm = kind[0] + str(oid)
        sid = 1000 + oid * 4 + TYPES[kind]
        point = row.get("center", row)
        lat, lon = point["lat"], point["lon"]
        if not (-90 <= lat <= 90 and -180 <= lon <= 180 and 1000 < sid < 2**53 and sid not in records):
            raise ValueError("Bad position or ID " + osm)
        brand = label(tags.get("brand:ru") or tags.get("brand", ""))
        ref = label(tags.get("ref", ""))
        grades = [code for k, code in FUEL_TAGS.items() if tags.get("fuel:" + k) == "yes"]
        if osm in ROUTE:
            y, x, number, station = ROUTE[osm]
            if brand != "Роснефть" or (number and ref != number) or max(abs(y - lat), abs(x - lon)) > 0.0004:
                raise ValueError("Review changed M-4 station " + osm)
            mapped[station] = dict(osm=osm, lat=lat, lon=lon, grades=grades)
            continue
        name = label(tags.get("name:ru") or tags.get("name") or brand or tags.get("operator") or "АЗС")
        if brand and brand.casefold() not in name.casefold():
            name = brand + " · " + name
        if ref and ref not in name:
            name += " №" + ref.lstrip("№ ")
        city = label(tags.get("addr:city", ""))
        address = label(tags.get("addr:full") or ", ".join(filter(None, [
            city, tags.get("addr:street") or tags.get("addr:place"), tags.get("addr:housenumber")])))
        records[sid] = dict(id=sid, osm=osm, lat=round(lat, 6), lon=round(lon, 6), name=name, address=address,
                            town=city or vicinity(towns, lat, lon), approx=not city, grades=grades)
    if {p["osm"] for p in mapped.values()} != ROUTE.keys() or len(records) < 15000:
        raise ValueError("Review station identities and export completeness")
    metadata = dict(as_of=data["osm3s"]["timestamp_osm_base"], source="© OpenStreetMap contributors",
                    license="ODbL 1.0")
    return metadata | {"rows": [records[k] for k in sorted(records)]}, metadata | {"stops": mapped}


if __name__ == "__main__":
    if sys.argv[1:] == ["--query"]:
        print(QUERY)
    else:
        with gzip.open(sys.argv[1], "rt", encoding="utf-8") as src:
            result, stops = build(json.load(src))
        out = Path(__file__).resolve().parents[1] / "data" / "ru.json.gz"
        payload = json.dumps(result, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        out.write_bytes(gzip.compress(payload.encode(), compresslevel=9, mtime=0))
        out.with_name("route-osm.json").write_text(
            json.dumps(stops, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(result["as_of"], len(result["rows"]), out.stat().st_size)
