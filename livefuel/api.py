"""One-worker LiveFuel service for the M-4 itinerary and the Russian OSM directory."""
from collections import Counter, OrderedDict, deque
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from itertools import chain, count
import gzip
import json
import re
from math import asin, cos, radians, sin, sqrt
from pathlib import Path
from statistics import median
import time
from typing import Annotated, Literal
from uuid import UUID

from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from livefuel import catalog

HERE = Path(__file__).resolve().parent
PLAN = HERE.parent / "docs" / "routes" / "zernograd-moscow-rosneft-ai95"
REGISTRY = json.loads(PLAN.with_suffix(".json").read_text(encoding="utf-8"))["fuel_stops"]
STATIONS = {s["livefuel_id"]: s for s in REGISTRY}
if (not REGISTRY or len(STATIONS) != len(REGISTRY) or
        set(catalog.PUMPS) != {s["route_stop_id"] for s in REGISTRY} or
        len({s["route_stop_id"] for s in REGISTRY}) != len(REGISTRY) or
        any(a["m4_km"] <= b["m4_km"] for a, b in zip(REGISTRY, REGISTRY[1:]))):
    raise ValueError("M-4 stops require unique identifiers and descending northbound markers")
FUELS = {"ai95": "АИ-95", "ai92": "АИ-92", "diesel": "ДТ"}
WINDOW = 3600
MAX_REPORTS = 256
Status = Literal["available", "queue", "low", "limited", "unavailable"]
app = FastAPI(title="LiveFuel", docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/web", StaticFiles(directory=HERE / "web"), name="web")


class Fuel(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["ai95", "ai92", "diesel"]
    availability: Status
    price: Decimal | None = Field(default=None, gt=0, le=999.99, decimal_places=2, allow_inf_nan=False)

    @field_validator("price", mode="before")
    @classmethod
    def validate_rubles(cls, value):
        # Match the clients. Reject boolean, non-finite, signed and exponent strings early.
        if value is not None and not re.fullmatch(r"[0-9]{1,3}(?:[.][0-9]{1,2})?", str(value)):
            raise ValueError("Use rubles with at most two decimal places")
        return value

    @model_validator(mode="after")
    def check_price(self):
        if self.availability == "unavailable" and self.price is not None:
            raise ValueError("No current price when unavailable")
        return self


class Report(BaseModel):
    model_config = ConfigDict(extra="forbid")
    station_id: int = Field(strict=True, gt=0)
    route_stop_id: str = Field(max_length=48)
    platform: Literal["android", "ios", "web"]
    observed_at: AwareDatetime
    general_status: Status
    fuels: list[Fuel] = Field(min_length=1, max_length=1)


# Async handlers update these bounded collections without yielding. Run one worker.
# Keep one observation per station, fuel and random client key. No location history.
observations = {(sid, code): OrderedDict() for sid in STATIONS for code in FUELS}
writes = deque(maxlen=90)
serial = count(1)


def stamp(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def prune(now):
    for slot, bucket in list(observations.items()):
        for key, (observed, _, _) in list(bucket.items()):
            if now - observed >= WINDOW:
                del bucket[key]
        if not bucket and slot[0] not in STATIONS:
            del observations[slot]
    while writes and writes[0] <= now - 60:
        writes.popleft()


def fuel_state(sid, code, now):
    recent = [(t, f) for t, _, f in observations.get((sid, code), {}).values() if 0 <= now - t < WINDOW]
    votes = Counter(f.availability for _, f in recent).most_common()
    status = "unknown"
    if votes and votes[0][1] > len(recent) / 2:
        status = votes[0][0]
    matching = [(t, f) for t, f in recent if f.availability == status]
    prices = [f.price for _, f in matching if f.price is not None]
    price = median(prices).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) if prices else None
    latest = max((t for t, _ in matching), default=None)
    # A status-only vote must never renew an old price.
    priced = max((t for t, f in matching if f.price is not None), default=None)
    # The next expiry can change a majority, a tie or the median, even if a newer
    # vote remains valid. Clients must discard the snapshot at that boundary.
    expiry = min((t + WINDOW for t, _ in recent), default=None)
    return dict(code=code, name=FUELS[code], status=status, reports=len(recent),
                supporting_reports=len(matching), price_reports=len(prices),
                price_min=float(min(prices)) if prices else None,
                price_max=float(max(prices)) if prices else None,
                valid_until=stamp(expiry) if expiry is not None else None,
                last_report_at=stamp(latest) if latest is not None else None,
                price_median=float(price) if price is not None else None,
                price_at=stamp(priced) if priced is not None else None)


def detail(station, now):
    sid = station["livefuel_id"]
    name = station["rosneft"]["station_id_label"] if sid in STATIONS else station["name"]
    return dict(id=sid, name=name,
                route_stop_id=station["route_stop_id"], currency="RUB", ttl_seconds=WINDOW,
                source="community", fuels=[fuel_state(sid, code, now) for code in FUELS])


@app.middleware("http")
async def response_policy(request: Request, call_next):
    response = await call_next(request)
    path = request.url.path
    public = path in ("/", "/sw.js", "/route.gpx", "/stops.json", "/ru.json") or path.startswith("/web/")
    response.headers["Cache-Control"] = "no-cache" if public else "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "geolocation=(), camera=(), microphone=()"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; base-uri 'none'; frame-ancestors 'none'; "
        "object-src 'none'; form-action 'self'")
    return response


@app.get("/")
async def home():
    return FileResponse(HERE / "web" / "index.html")


@app.get("/sw.js")
async def worker():
    return FileResponse(HERE / "web" / "sw.js", media_type="text/javascript")


def route_stop(s):
    pump = catalog.PUMPS[s["route_stop_id"]]
    return dict(id=s["livefuel_id"], name=s["rosneft"]["station_id_label"],
                route_stop_id=s["route_stop_id"], grades=pump["grades"],
                pump={"lat": pump["lat"], "lon": pump["lon"], "osm": pump["osm"]},
                lat=s["lat"], lon=s["lon"], km=s["m4_km"], verified=s["rosneft"]["official_identity_verified"],
                address=s["rosneft"]["address"], check_url=s["gdebenz"]["primary_url"])


@app.get("/stops.json")
async def offline_stops():
    return [route_stop(s) for s in REGISTRY]


@app.get("/ru.json")
async def directory(request: Request):
    # The compact offline bundle contains only public OSM data, never driver observations.
    if "gzip" in [token.strip() for token in request.headers.get("accept-encoding", "").split(",")]:
        return FileResponse(catalog.FILE, media_type="application/json",
                            headers={"Content-Encoding": "gzip", "Vary": "Accept-Encoding"})
    return Response(gzip.decompress(catalog.FILE.read_bytes()), media_type="application/json",
                    headers={"Vary": "Accept-Encoding"})


@app.get("/api/v1/activity")
async def activity():
    """Only nonempty buckets. Clients filter locally without transmitting search terms."""
    now = time.time()
    prune(now)
    active = {}
    for (sid, code), bucket in observations.items():
        if bucket:
            active.setdefault(sid, []).append(fuel_state(sid, code, now))
    return active


@app.get("/route.gpx")
async def route():
    return FileResponse(PLAN.with_suffix(".gpx"), media_type="application/gpx+xml",
                        filename=PLAN.name + ".gpx")


@app.get("/healthz")
async def health():
    prune(time.time())
    return {"ok": True, "stations": len(STATIONS), "ttl_seconds": WINDOW, "schema": 2,
            "catalog_stations": len(catalog.POINTS) + len(STATIONS), "catalog_as_of": catalog.AS_OF}


@app.get("/api/v1/stations")
async def stations():
    now = time.time()
    prune(now)
    return [route_stop(s) | detail(s, now) for s in REGISTRY]


def distance_km(lat, lon, other_lat, other_lon):
    a = sin(radians(lat - other_lat) / 2) ** 2 + (
        cos(radians(lat)) * cos(radians(other_lat)) * sin(radians(lon - other_lon) / 2) ** 2)
    return 12742 * asin(sqrt(min(1, a)))


@app.get("/api/v1/stations/nearby")
async def nearby(lat: Annotated[float, Query(ge=-90, le=90)],
                 lon: Annotated[float, Query(ge=-180, le=180)],
                 radius_km: Annotated[float, Query(gt=0, le=1)] = 0.1,
                 limit: Annotated[int, Query(ge=1, le=3)] = 1):
    """Compatibility lookup for a selected POI. Mobile route clients use ids."""
    matches = []
    for sid, station in chain(STATIONS.items(), catalog.candidates(lat, lon)):
        distance = distance_km(lat, lon, station["lat"], station["lon"])
        if sid in STATIONS:
            pump = catalog.PUMPS[station["route_stop_id"]]
            distance = min(distance, distance_km(lat, lon, pump["lat"], pump["lon"]))
        if distance <= radius_km:
            matches.append(dict(id=sid, route_stop_id=station["route_stop_id"], distance_km=distance))
    return sorted(matches, key=lambda x: x["distance_km"])[:limit]


@app.get("/api/v1/stations/{station_id}")
async def station_detail(station_id: int):
    station = STATIONS.get(station_id) or catalog.POINTS.get(station_id)
    if station is None:
        raise HTTPException(404)
    now = time.time()
    prune(now)
    return detail(station, now)


@app.post("/api/v1/reports", status_code=201)
async def report(request: Request, x_device_id: Annotated[UUID, Header()]):
    if request.headers.get("sec-fetch-site", "none") == "cross-site":
        raise HTTPException(403)
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
        raise HTTPException(415)
    body = bytearray()
    async for part in request.stream():
        if len(body) + len(part) > 2048:
            raise HTTPException(413)
        body.extend(part)
    try:
        data = Report.model_validate_json(body)
    except ValidationError:
        return JSONResponse({"detail": "Invalid report"}, status_code=422)
    station = STATIONS.get(data.station_id) or catalog.POINTS.get(data.station_id)
    if not station or station["route_stop_id"] != data.route_stop_id:
        raise HTTPException(404)
    now = time.time()
    observed = data.observed_at.timestamp()
    fuel = data.fuels[0]
    if not -30 <= now - observed <= 300 or data.general_status != fuel.availability:
        raise HTTPException(422, "Check time and status")
    prune(now)
    if len(writes) >= writes.maxlen:
        raise HTTPException(429, "Please wait before reporting again", headers={"Retry-After": "60"})
    bucket = observations.setdefault((data.station_id, fuel.type), OrderedDict())
    old = bucket.get(x_device_id)
    observed = min(observed, now)
    if old and (now - old[1] < 30 or observed <= old[0]):
        raise HTTPException(429, "Please wait before reporting again", headers={"Retry-After": "60"})
    if not old and len(bucket) >= MAX_REPORTS:
        raise HTTPException(429, "Station report capacity reached")
    writes.append(now)
    bucket[x_device_id] = (observed, now, fuel)
    return {"id": next(serial), "station": detail(station, now)}
