"""Small in-process index for validating OSM station identifiers. No external API dependency."""
from collections import defaultdict
import gzip
import json
from math import floor
from pathlib import Path
import re

FILE = Path(__file__).with_name("data") / "ru.json.gz"


def load():
    with gzip.open(FILE, "rt", encoding="utf-8") as src:
        data = json.load(src)
    points, cells = {}, defaultdict(list)
    for row in data["rows"]:
        sid, osm, y, x = row["id"], row["osm"], row["lat"], row["lon"]
        if (not re.fullmatch(r"[nwr][1-9][0-9]+", osm) or sid in points or
                sid != int(osm[1:]) * 4 + "nwr".index(osm[0]) + 1000 or
                not 1000 < sid < 2**53 or not -90 <= y <= 90 or not -180 <= x <= 180):
            raise ValueError("Invalid catalog row")
        points[sid] = {"livefuel_id": sid, "route_stop_id": "osm-" + osm,
                       "name": row["name"], "lat": y, "lon": x}
        cells[floor(y * 10), floor(x * 10)].append(sid)
    return data["as_of"], points, cells


AS_OF, POINTS, CELLS = load()
route = json.loads(FILE.with_name("route-osm.json").read_text(encoding="utf-8"))
if route["as_of"] != AS_OF:
    raise ValueError("Update both OSM files from the same snapshot")
PUMPS = route["stops"]


def candidates(lat, lon):
    # The API radius is at most 1 km. Even at 83°N one 0.1° longitude cell is wider.
    for y in range(floor(lat * 10) - 1, floor(lat * 10) + 2):
        for x in range(floor(lon * 10) - 1, floor(lon * 10) + 2):
            for sid in CELLS.get((y, (x + 1800) % 3600 - 1800), ()):
                yield sid, POINTS[sid]
