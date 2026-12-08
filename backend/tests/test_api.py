"""End-to-end API tests through the mounted /api/v1 app, inside a rolled-back transaction."""

import uuid
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from app.core.config import settings
from app.core.database import get_db, get_redis
from app.core.security import hash_password
from app.main import api_v1, app
from app.models import Company, CompanyType, Device, DeviceType, ShipmentLeg, User, UserRole

PASSWORD = "Test@12345"
DHUNCHE_YARD = (28.1110, 85.2970)
OUTSIDE = (28.1300, 85.3100)


@pytest.fixture
async def client(session, redis):
    async def _db():
        yield session

    async def _redis():
        return redis

    api_v1.dependency_overrides[get_db] = _db
    api_v1.dependency_overrides[get_redis] = _redis
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test/api/v1") as c:
        yield c
    api_v1.dependency_overrides.clear()


@pytest.fixture
async def world(session, corridor_shipment):
    tag = uuid.uuid4().hex[:6]
    phone = lambda n: f"+97798{int(tag, 16) % 10**6:06d}{n}"  # noqa: E731
    owner = User(full_name="Owner", phone_number=phone(1), password_hash=hash_password(PASSWORD),
                 role=UserRole.SME_OWNER, company_id=corridor_shipment.importer_id)
    driver = User(full_name="Driver", phone_number=phone(2), password_hash=hash_password(PASSWORD), role=UserRole.DRIVER)
    other_co = Company(name=f"Other {tag}", pan_vat_no=str(uuid.uuid4().int)[:9], company_type=CompanyType.IMPORTER)
    session.add_all([owner, driver, other_co])
    await session.flush()
    outsider = User(full_name="Outsider", phone_number=phone(3), password_hash=hash_password(PASSWORD),
                    role=UserRole.SME_OWNER, company_id=other_co.company_id)
    device = Device(device_identifier=f"TEST-{tag}", device_type=DeviceType.MOBILE_APP,
                    company_id=corridor_shipment.importer_id)
    session.add_all([outsider, device])
    await session.flush()
    session.add(ShipmentLeg(shipment_id=corridor_shipment.shipment_id, leg_sequence=2, device_id=device.device_id,
                            driver_phone=driver.phone_number, started_at=datetime.now(timezone.utc) - timedelta(hours=3)))
    await session.flush()
    return {"owner": owner, "driver": driver, "outsider": outsider, "device": device, "shipment": corridor_shipment}


async def _token(client, user) -> dict:
    r = await client.post("/auth/login", json={"phone_number": user.phone_number, "password": PASSWORD})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


async def test_docs_served_separately(client):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as root:
        assert (await root.get("/api/v1/docs")).status_code == 200
        spec = (await root.get("/api/v1/openapi.json")).json()
        assert "/telemetry" in spec["paths"] and "/health" not in spec["paths"]


async def test_login_rejects_bad_password(client, world):
    r = await client.post("/auth/login", json={"phone_number": world["owner"].phone_number, "password": "wrong-pass"})
    assert r.status_code == 401


async def test_full_tracking_flow(client, world):
    driver_h = await _token(client, world["driver"])
    owner_h = await _token(client, world["owner"])
    sid = str(world["shipment"].shipment_id)
    t0 = datetime.now(timezone.utc) - timedelta(hours=2)

    def fix(lat, lon, minutes, **extra):
        return {"device_identifier": world["device"].device_identifier, "latitude": lat, "longitude": lon,
                "recorded_at": (t0 + timedelta(minutes=minutes)).isoformat(), "speed_kmh": 0, "accuracy_m": 10, **extra}

    statuses = []
    for k, (pt, m) in enumerate([(OUTSIDE, 0)] + [(DHUNCHE_YARD, 5 + i) for i in range(4)] + [(OUTSIDE, 60 + i) for i in range(4)]):
        r = await client.post("/telemetry", json=fix(*pt, m), headers=driver_h)
        assert r.status_code == 201, r.text
        body = r.json()
        assert body["shipment_id"] == sid
        statuses.append(body["shipment_status"])
    assert "AT_CUSTOMS" in statuses and statuses[-1] == "IN_TRANSIT"
    assert body["predicted_eta"] is not None and body["remaining_distance_km"] > 40

    r = await client.get(f"/shipments/{sid}/alerts", headers=owner_h)
    types = [a["event_type"] for a in r.json()["items"]]
    assert {"ENTER_PORT", "EXIT_CUSTOMS"} <= set(types)

    r = await client.get(f"/shipments/{sid}/tracking", headers=owner_h)
    assert r.status_code == 200
    snap = r.json()
    assert snap["current_position"] is not None and snap["active_leg_sequence"] == 2

    r = await client.get(f"/shipments/{sid}/track", headers=owner_h)
    assert len(r.json()) == 9

    r = await client.get("/shipments", headers=owner_h)
    assert sid in [s["shipment_id"] for s in r.json()["items"]]

    r = await client.get("/alerts", headers=owner_h, params={"shipment_id": sid, "event_type": ["EXIT_CUSTOMS"]})
    assert r.json()["total"] == 1


async def test_scope_hides_other_companies_shipments(client, world):
    h = await _token(client, world["outsider"])
    sid = world["shipment"].shipment_id
    assert (await client.get(f"/shipments/{sid}", headers=h)).status_code == 404
    assert sid not in [s["shipment_id"] for s in (await client.get("/shipments", headers=h)).json()["items"]]


async def test_device_key_and_unknown_device(client, world):
    payload = {"device_identifier": world["device"].device_identifier, "latitude": 28.13, "longitude": 85.31,
               "recorded_at": datetime.now(timezone.utc).isoformat()}
    assert (await client.post("/telemetry", json=payload)).status_code == 401
    r = await client.post("/telemetry", json=payload, headers={"X-Device-Key": settings.DEVICE_INGEST_KEY})
    assert r.status_code == 201
    payload["device_identifier"] = "NO-SUCH-DEVICE"
    r = await client.post("/telemetry", json=payload, headers={"X-Device-Key": settings.DEVICE_INGEST_KEY})
    assert r.status_code == 404


async def test_owner_cannot_submit_telemetry_or_create_geofence(client, world):
    h = await _token(client, world["owner"])
    payload = {"device_identifier": world["device"].device_identifier, "latitude": 28.13, "longitude": 85.31,
               "recorded_at": datetime.now(timezone.utc).isoformat()}
    assert (await client.post("/telemetry", json=payload, headers=h)).status_code == 403
    poly = {"type": "Polygon", "coordinates": [[[85.0, 27.0], [85.1, 27.0], [85.1, 27.1], [85.0, 27.0]]]}
    r = await client.post("/geofences", json={"name": "x", "zone_type": "REST_AREA", "boundary": poly}, headers=h)
    assert r.status_code == 403


async def test_create_shipment_with_legs_and_validation(client, world):
    h = await _token(client, world["owner"])
    body = {
        "importer_id": str(world["owner"].company_id), "tracking_code": f"NPL-CN-{uuid.uuid4().hex[:6].upper()}",
        "cargo_description": "Garments", "origin_name": "Gyirong", "destination_name": "Kathmandu",
        "destination_location": {"latitude": 27.6615, "longitude": 85.2910},
        "legs": [{"leg_sequence": 1, "vehicle_plate_no": "BA 1 KHA 1", "device_id": str(world["device"].device_id)}],
    }
    r = await client.post("/shipments", json=body, headers=h)
    assert r.status_code == 201, r.text
    assert r.json()["legs"][0]["leg_sequence"] == 1
    assert r.json()["destination_location"] == {"latitude": 27.6615, "longitude": 85.291}
    assert (await client.post("/shipments", json=body, headers=h)).status_code == 409
    body["tracking_code"] = "bad code"
    assert (await client.post("/shipments", json=body, headers=h)).status_code == 422


async def test_cold_chain_shipment_and_excursion_alert(client, world, session):
    owner_h = await _token(client, world["owner"])
    sid = str(world["shipment"].shipment_id)
    r = await client.patch(f"/shipments/{sid}", headers=owner_h,
                           json={"cold_chain_enabled": True, "temp_min_c": 2, "temp_max_c": 8})
    assert r.status_code == 200 and r.json()["cold_chain_enabled"] is True
    bad = await client.patch(f"/shipments/{sid}", headers=owner_h, json={"temp_min_c": 9, "temp_max_c": 8})
    assert bad.status_code == 422

    driver_h = await _token(client, world["driver"])
    t = datetime.now(timezone.utc) - timedelta(minutes=10)
    r = await client.post("/telemetry", headers=driver_h, json={
        "device_identifier": world["device"].device_identifier, "latitude": 28.16, "longitude": 85.345,
        "recorded_at": t.isoformat(), "temperature_c": 11.5, "humidity_pct": 50})
    assert r.status_code == 201, r.text
    assert "TEMPERATURE_EXCURSION" in [a["event_type"] for a in r.json()["alerts"]]
    track = (await client.get(f"/shipments/{sid}/track", headers=owner_h)).json()
    assert track[-1]["temperature_c"] == 11.5


async def test_driver_assignments_and_device_binding(client, world, session):
    driver_h = await _token(client, world["driver"])
    r = await client.get("/driver/assignments", headers=driver_h)
    assert r.status_code == 200
    [a] = [x for x in r.json() if x["shipment"]["shipment_id"] == str(world["shipment"].shipment_id)]
    assert a["device_identifier"] == world["device"].device_identifier and a["leg"]["leg_sequence"] == 2

    # Another driver may not report for this device.
    other = User(full_name="Other driver", phone_number="+9779811111111", password_hash=hash_password(PASSWORD),
                 role=UserRole.DRIVER)
    session.add(other)
    await session.flush()
    r = await client.post("/telemetry", headers=await _token(client, other), json={
        "device_identifier": world["device"].device_identifier, "latitude": 28.13, "longitude": 85.31,
        "recorded_at": datetime.now(timezone.utc).isoformat()})
    assert r.status_code == 403


async def test_device_scope_and_assignment_rules(client, world, session):
    outsider_h = await _token(client, world["outsider"])
    items = (await client.get("/devices", headers=outsider_h)).json()["items"]
    assert world["device"].device_identifier not in [d["device_identifier"] for d in items]
    assert (await client.get(f"/devices/{world['device'].device_id}", headers=outsider_h)).status_code == 404

    r = await client.post("/devices", headers=outsider_h, json={"device_identifier": f"OUT-{uuid.uuid4().hex[:6]}",
                                                                  "device_type": "IOT_TRACKER"})
    assert r.status_code == 201 and r.json()["company_id"] == str(world["outsider"].company_id)
    foreign_device = r.json()["device_id"]

    owner_h = await _token(client, world["owner"])
    sid = world["shipment"].shipment_id
    r = await client.post(f"/shipments/{sid}/legs", headers=owner_h, json={"leg_sequence": 3, "device_id": foreign_device})
    assert r.status_code == 403


async def test_analytics_endpoints(client, world):
    driver_h = await _token(client, world["driver"])
    t0 = datetime.now(timezone.utc) - timedelta(hours=3)
    pts = [(OUTSIDE, 0)] + [(DHUNCHE_YARD, 5 + i) for i in range(6)] + [(OUTSIDE, 120 + i) for i in range(4)]
    for (lat, lon), m in pts:
        r = await client.post("/telemetry", headers=driver_h, json={
            "device_identifier": world["device"].device_identifier, "latitude": lat, "longitude": lon,
            "recorded_at": (t0 + timedelta(minutes=m)).isoformat(), "speed_kmh": 0, "accuracy_m": 10})
        assert r.status_code == 201

    owner_h = await _token(client, world["owner"])
    s = (await client.get("/analytics/summary", headers=owner_h)).json()
    assert s["shipments_by_status"]["IN_TRANSIT"] >= 1 and s["alerts_last_24h"].get("ENTER_PORT", 0) >= 1

    dwell = (await client.get("/analytics/customs-dwell", headers=owner_h)).json()
    yard = [d for d in dwell if d["geofence_name"].startswith("Test Yard")]
    assert yard and yard[0]["completed_visits"] == 1 and 1.5 < yard[0]["mean_hours"] < 2.5

    hs = (await client.get("/analytics/stop-hotspots", headers=owner_h, params={"min_samples": 3})).json()
    assert hs["points_analysed"] >= 3
    assert any(h["sanctioned"] and h["geofence_name"].startswith("Test Yard") for h in hs["hotspots"])

    assert (await client.get("/analytics/summary", headers=driver_h)).status_code == 403


async def test_company_directory_for_company_users_not_drivers(client, world):
    owner_h = await _token(client, world["owner"])
    r = await client.get("/companies", headers=owner_h, params={"company_type": "IMPORTER", "limit": 200})
    assert r.status_code == 200 and str(world["outsider"].company_id) in [c["company_id"] for c in r.json()["items"]]
    assert (await client.get("/companies", headers=await _token(client, world["driver"]))).status_code == 403
    r = await client.post("/companies", headers=owner_h, json={"name": "X Co", "pan_vat_no": "612345678", "company_type": "IMPORTER"})
    assert r.status_code == 403
