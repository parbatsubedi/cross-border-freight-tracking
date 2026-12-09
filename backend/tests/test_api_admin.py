"""Geofence, company, device and alert-feed endpoints: CRUD, validation, permissions and scoping."""

import uuid
from datetime import datetime, timedelta, timezone

import httpx

from app.core.database import engine, redis_client
from app.main import app
from app.models import AlertEvent, AlertEventType
from tests.support import OUTSIDE, fix, minutes_ago, token


def _square(lon: float, lat: float, d: float = 0.002) -> dict:
    return {"type": "Polygon", "coordinates": [[[lon, lat], [lon + d, lat], [lon + d, lat + d], [lon, lat + d], [lon, lat]]]}


def _unique(prefix: str) -> str:
    return f"{prefix} {uuid.uuid4().hex[:6]}"


# ---------------------------------------------------------------- health

async def test_health_reports_postgis_and_redis():
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
            r = await c.get("/health")
    finally:
        # /health uses the app's global pools; release connections bound to this test's event loop.
        await engine.dispose()
        await redis_client.connection_pool.disconnect()
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["checks"]["postgis"]["status"] == "ok" and body["checks"]["redis"]["status"] == "ok"


# ---------------------------------------------------------------- geofences

async def test_geofence_crud_lifecycle(client, world):
    h = await token(client, world["admin"])
    name = _unique("Kerung Rest Stop")
    r = await client.post("/geofences", headers=h, json={"name": name, "zone_type": "REST_AREA",
                                                          "boundary": _square(85.10, 28.30)})
    assert r.status_code == 201, r.text
    g = r.json()
    gid = g["geofence_id"]
    assert g["is_active"] is True and g["boundary"]["type"] == "Polygon"
    assert g["boundary"]["coordinates"][0][0] == [85.10, 28.30]

    assert (await client.get(f"/geofences/{gid}", headers=h)).json()["name"] == name

    r = await client.patch(f"/geofences/{gid}", headers=h, json={"is_active": False, "boundary": _square(85.20, 28.40)})
    assert r.status_code == 200 and r.json()["is_active"] is False
    assert r.json()["boundary"]["coordinates"][0][0] == [85.20, 28.40]

    active = [x["geofence_id"] for x in (await client.get("/geofences", headers=h)).json()]
    every = [x["geofence_id"] for x in (await client.get("/geofences", headers=h, params={"active_only": False})).json()]
    assert gid not in active and gid in every

    assert (await client.delete(f"/geofences/{gid}", headers=h)).status_code == 204
    assert (await client.get(f"/geofences/{gid}", headers=h)).status_code == 404
    assert (await client.delete(f"/geofences/{gid}", headers=h)).status_code == 404
    assert (await client.patch(f"/geofences/{gid}", headers=h, json={"is_active": True})).status_code == 404


async def test_geofence_duplicate_name_conflicts(client, world):
    h = await token(client, world["admin"])
    body = {"name": _unique("Dup Zone"), "zone_type": "CUSTOMS_YARD", "boundary": _square(85.0, 28.0)}
    assert (await client.post("/geofences", headers=h, json=body)).status_code == 201
    assert (await client.post("/geofences", headers=h, json=body)).status_code == 409


async def test_geofence_polygon_validation(client, world):
    h = await token(client, world["admin"])
    bad_shapes = {
        "unclosed": [[[85.0, 28.0], [85.1, 28.0], [85.1, 28.1], [85.0, 28.1]]],
        "too few points": [[[85.0, 28.0], [85.1, 28.0], [85.0, 28.0]]],
        "self-intersecting": [[[85.0, 28.0], [85.1, 28.1], [85.1, 28.0], [85.0, 28.1], [85.0, 28.0]]],
        "zero area": [[[85.0, 28.0], [85.1, 28.0], [85.2, 28.0], [85.0, 28.0]]],
        "no rings": [],
        "latitude out of range": [[[85.0, 95.0], [85.1, 95.0], [85.1, 95.1], [85.0, 95.0]]],
    }
    for label, coords in bad_shapes.items():
        body = {"name": _unique("Bad"), "zone_type": "REST_AREA", "boundary": {"type": "Polygon", "coordinates": coords}}
        assert (await client.post("/geofences", headers=h, json=body)).status_code == 422, label
    body = {"name": _unique("Bad"), "zone_type": "LAKE", "boundary": _square(85.0, 28.0)}
    assert (await client.post("/geofences", headers=h, json=body)).status_code == 422


async def test_geofence_writes_are_admin_only(client, world, session):
    admin_h = await token(client, world["admin"])
    gid = (await client.post("/geofences", headers=admin_h, json={"name": _unique("Admin Zone"), "zone_type": "REST_AREA",
                                                                   "boundary": _square(85.3, 28.2)})).json()["geofence_id"]
    for who in ("owner", "agent", "driver"):
        h = await token(client, world[who])
        assert (await client.get(f"/geofences/{gid}", headers=h)).status_code == 200  # everyone can read
        assert (await client.patch(f"/geofences/{gid}", headers=h, json={"is_active": False})).status_code == 403
        assert (await client.delete(f"/geofences/{gid}", headers=h)).status_code == 403


async def test_geofence_geojson_filters_and_contains(client, world):
    h = await token(client, world["owner"])
    fc = (await client.get("/geofences/geojson", headers=h, params={"zone_type": "CUSTOMS_YARD"})).json()
    assert fc["type"] == "FeatureCollection" and fc["features"]
    feature = fc["features"][0]
    assert feature["geometry"]["type"] == "Polygon" and feature["id"] == feature["properties"]["geofence_id"]
    assert {f["properties"]["zone_type"] for f in fc["features"]} == {"CUSTOMS_YARD"}

    listed = (await client.get("/geofences", headers=h, params={"zone_type": "DESTINATION"})).json()
    assert listed and {g["zone_type"] for g in listed} == {"DESTINATION"}

    inside = (await client.get("/geofences/contains", headers=h, params={"latitude": 28.1110, "longitude": 85.2970})).json()
    assert any(g["name"].startswith("Test Yard") for g in inside["inside"])
    outside = (await client.get("/geofences/contains", headers=h, params={"latitude": OUTSIDE[0], "longitude": OUTSIDE[1]})).json()
    assert outside["inside"] == []
    r = await client.get("/geofences/contains", headers=h, params={"latitude": 91, "longitude": 85})
    assert r.status_code == 422


async def test_inactive_geofence_does_not_trigger_milestones(client, world, session):
    admin_h = await token(client, world["admin"])
    yards = (await client.get("/geofences", headers=admin_h, params={"zone_type": "CUSTOMS_YARD"})).json()
    [yard] = [g for g in yards if g["name"].startswith("Test Yard") and g["name"].endswith(world["shipment"].tracking_code[-8:])]
    await client.patch(f"/geofences/{yard['geofence_id']}", headers=admin_h, json={"is_active": False})

    driver_h = await token(client, world["driver"])
    for i in range(4):
        r = await client.post("/telemetry", headers=driver_h, json=fix(world["device"], 28.1110, 85.2970, minutes_ago(20 - i)))
        assert r.status_code == 201
        assert "ENTER_PORT" not in [a["event_type"] for a in r.json()["alerts"]]
    assert r.json()["shipment_status"] == "IN_TRANSIT"


# ---------------------------------------------------------------- companies

async def test_company_admin_crud_and_conflicts(client, world):
    h = await token(client, world["admin"])
    pan = str(uuid.uuid4().int)[:9]
    body = {"name": _unique("Himalayan Traders"), "pan_vat_no": pan, "company_type": "EXPORTER"}
    r = await client.post("/companies", headers=h, json=body)
    assert r.status_code == 201
    cid = r.json()["company_id"]
    assert (await client.post("/companies", headers=h, json={**body, "name": _unique("Clone")})).status_code == 409

    r = await client.patch(f"/companies/{cid}", headers=h, json={"name": "Himalayan Traders Pvt. Ltd."})
    assert r.status_code == 200 and r.json()["name"] == "Himalayan Traders Pvt. Ltd."
    assert (await client.get(f"/companies/{cid}", headers=h)).json()["pan_vat_no"] == pan
    assert (await client.get(f"/companies/{uuid.uuid4()}", headers=h)).status_code == 404
    assert (await client.patch(f"/companies/{uuid.uuid4()}", headers=h, json={"name": "Nobody"})).status_code == 404

    for bad in ({"pan_vat_no": "12AB"}, {"company_type": "BANK"}, {"name": ""}):
        assert (await client.post("/companies", headers=h, json={**body, **bad})).status_code == 422, bad


async def test_company_directory_search_and_permissions(client, world):
    agent_h = await token(client, world["agent"])
    name = world["agent_company"].name
    r = await client.get("/companies", headers=agent_h, params={"q": name.lower()})
    assert r.status_code == 200 and [c["name"] for c in r.json()["items"]] == [name]
    r = await client.get("/companies", headers=agent_h, params={"company_type": "CLEARING_AGENT", "limit": 200})
    assert {c["company_type"] for c in r.json()["items"]} == {"CLEARING_AGENT"}
    assert (await client.get(f"/companies/{world['other_company'].company_id}", headers=agent_h)).status_code == 200

    owner_h = await token(client, world["owner"])
    cid = world["owner"].company_id
    assert (await client.patch(f"/companies/{cid}", headers=owner_h, json={"name": "Mine now"})).status_code == 403
    driver_h = await token(client, world["driver"])
    assert (await client.get(f"/companies/{cid}", headers=driver_h)).status_code == 403


# ---------------------------------------------------------------- devices

async def test_device_filters_and_validation(client, world):
    h = await token(client, world["owner"])
    ident = f"IMEI{uuid.uuid4().int % 10**11:011d}"
    r = await client.post("/devices", headers=h, json={"device_identifier": ident, "device_type": "IOT_TRACKER",
                                                        "is_active": True})
    assert r.status_code == 201 and r.json()["last_seen_at"] is None
    assert (await client.post("/devices", headers=h, json={"device_identifier": ident, "device_type": "IOT_TRACKER"})).status_code == 409
    assert (await client.post("/devices", headers=h, json={"device_identifier": "x", "device_type": "IOT_TRACKER"})).status_code == 422
    assert (await client.post("/devices", headers=h, json={"device_identifier": "bad id!", "device_type": "IOT_TRACKER"})).status_code == 422

    items = (await client.get("/devices", headers=h, params={"q": ident[-6:]})).json()["items"]
    assert [d["device_identifier"] for d in items] == [ident]
    items = (await client.get("/devices", headers=h, params={"device_type": "MOBILE_APP"})).json()["items"]
    assert world["device"].device_identifier in [d["device_identifier"] for d in items]
    assert ident not in [d["device_identifier"] for d in items]


async def test_device_ownership_transfer_admin_only(client, world):
    owner_h = await token(client, world["owner"])
    admin_h = await token(client, world["admin"])
    did = world["device"].device_id
    other = str(world["outsider"].company_id)
    assert (await client.patch(f"/devices/{did}", headers=owner_h, json={"company_id": other})).status_code == 403
    r = await client.patch(f"/devices/{did}", headers=admin_h, json={"company_id": other})
    assert r.status_code == 200 and r.json()["company_id"] == other
    # The previous owner no longer sees it.
    assert (await client.get(f"/devices/{did}", headers=owner_h)).status_code == 404
    assert (await client.patch(f"/devices/{did}", headers=admin_h, json={"company_id": str(uuid.uuid4())})).status_code == 409


async def test_admin_device_with_unknown_company(client, world):
    h = await token(client, world["admin"])
    r = await client.post("/devices", headers=h, json={"device_identifier": f"ADM-{uuid.uuid4().hex[:6]}",
                                                        "device_type": "IOT_TRACKER", "company_id": str(uuid.uuid4())})
    assert r.status_code == 422


async def test_deactivated_device_rejected_and_last_seen_updated(client, world):
    owner_h = await token(client, world["owner"])
    driver_h = await token(client, world["driver"])
    did = world["device"].device_id

    t = minutes_ago(5)
    assert (await client.post("/telemetry", headers=driver_h, json=fix(world["device"], *OUTSIDE, t))).status_code == 201
    seen = (await client.get(f"/devices/{did}", headers=owner_h)).json()["last_seen_at"]
    assert datetime.fromisoformat(seen) == t

    r = await client.patch(f"/devices/{did}", headers=owner_h, json={"is_active": False})
    assert r.status_code == 200 and r.json()["is_active"] is False
    assert (await client.get("/devices", headers=owner_h, params={"is_active": False})).json()["total"] >= 1
    r = await client.post("/telemetry", headers=driver_h, json=fix(world["device"], *OUTSIDE))
    assert r.status_code == 403
    assert (await client.get(f"/devices/{uuid.uuid4()}", headers=owner_h)).status_code == 404


# ---------------------------------------------------------------- alert feed

async def test_alert_feed_filters_and_scope(client, world, session):
    sid = world["shipment"].shipment_id
    now = datetime.now(timezone.utc)
    session.add_all([
        AlertEvent(shipment_id=sid, event_type=AlertEventType.LONG_STOP_ANOMALY, occurred_at=now - timedelta(hours=5), details={}),
        AlertEvent(shipment_id=sid, event_type=AlertEventType.ROUTE_DEVIATION, occurred_at=now - timedelta(minutes=30),
                   details={"route_offset_m": 812.0}),
        AlertEvent(shipment_id=sid, event_type=AlertEventType.TAMPER_ALERT, occurred_at=now - timedelta(minutes=10), details={}),
    ])
    await session.flush()
    h = await token(client, world["owner"])

    r = await client.get("/alerts", headers=h, params={"shipment_id": str(sid)})
    times = [a["occurred_at"] for a in r.json()["items"]]
    assert r.json()["total"] == 3 and times == sorted(times, reverse=True)

    r = await client.get("/alerts", headers=h, params={"shipment_id": str(sid), "since": (now - timedelta(hours=1)).isoformat()})
    assert {a["event_type"] for a in r.json()["items"]} == {"ROUTE_DEVIATION", "TAMPER_ALERT"}

    r = await client.get("/alerts", headers=h, params={"shipment_id": str(sid), "event_type": ["TAMPER_ALERT", "LONG_STOP_ANOMALY"]})
    assert r.json()["total"] == 2

    r = await client.get(f"/shipments/{sid}/alerts", headers=h, params={"event_type": "ROUTE_DEVIATION"})
    assert r.json()["total"] == 1 and r.json()["items"][0]["details"]["route_offset_m"] == 812.0
    r = await client.get(f"/shipments/{sid}/alerts", headers=h, params={"limit": 1, "offset": 1})
    assert len(r.json()["items"]) == 1 and r.json()["total"] == 3

    outsider_h = await token(client, world["outsider"])
    r = await client.get("/alerts", headers=outsider_h, params={"shipment_id": str(sid)})
    assert r.json()["total"] == 0
    assert (await client.get(f"/shipments/{sid}/alerts", headers=outsider_h)).status_code == 404
    assert (await client.get("/alerts", headers=h, params={"event_type": "NOT_A_TYPE"})).status_code == 422


async def test_health_reports_degraded_when_redis_is_down(monkeypatch):
    async def boom(*_a, **_k):
        raise ConnectionError("redis unreachable")

    monkeypatch.setattr(redis_client, "ping", boom)
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
            r = await c.get("/health")
    finally:
        await engine.dispose()
    assert r.status_code == 503
    body = r.json()
    assert body["status"] == "degraded" and body["checks"]["redis"]["status"] == "error"
    assert body["checks"]["postgis"]["status"] == "ok"
