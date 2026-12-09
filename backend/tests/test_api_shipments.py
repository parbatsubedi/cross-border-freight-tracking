"""Shipment endpoints: listing/search, creation rules, updates, legs, tracking, track history and ETA."""

import uuid
from datetime import datetime, timedelta, timezone

from tests.support import DHUNCHE_YARD, OUTSIDE, fix, minutes_ago, token


def _code() -> str:
    return f"NPL-CN-{uuid.uuid4().hex[:6].upper()}"


def _body(importer_id, **extra) -> dict:
    return {"importer_id": str(importer_id), "tracking_code": _code(), "cargo_description": "Solar inverters",
            "origin_name": "Gyirong Port", "destination_name": "Chobhar Dry Port", **extra}


# ---------------------------------------------------------------- listing & lookup

async def test_list_filters_search_and_pagination(client, world):
    h = await token(client, world["owner"])
    sh = world["shipment"]

    r = await client.get("/shipments", headers=h, params={"status": "IN_TRANSIT"})
    assert str(sh.shipment_id) in [s["shipment_id"] for s in r.json()["items"]]
    r = await client.get("/shipments", headers=h, params={"status": "DELIVERED"})
    assert str(sh.shipment_id) not in [s["shipment_id"] for s in r.json()["items"]]

    for q in (sh.tracking_code.lower(), "TEST CARGO"):
        r = await client.get("/shipments", headers=h, params={"q": q})
        assert [s["shipment_id"] for s in r.json()["items"]] == [str(sh.shipment_id)], q
    assert (await client.get("/shipments", headers=h, params={"q": "no-such-thing-xyz"})).json()["total"] == 0

    for _ in range(3):
        assert (await client.post("/shipments", headers=h, json=_body(world["owner"].company_id))).status_code == 201
    page1 = (await client.get("/shipments", headers=h, params={"limit": 2})).json()
    page2 = (await client.get("/shipments", headers=h, params={"limit": 2, "offset": 2})).json()
    assert page1["total"] == 4 and len(page1["items"]) == 2 and len(page2["items"]) == 2
    created = [s["created_at"] for s in page1["items"] + page2["items"]]
    assert created == sorted(created, reverse=True)
    assert (await client.get("/shipments", headers=h, params={"limit": 101})).status_code == 422
    assert (await client.get("/shipments", headers=h, params={"status": "LOST"})).status_code == 422


async def test_by_code_lookup_is_case_insensitive_and_scoped(client, world):
    code = world["shipment"].tracking_code
    owner_h = await token(client, world["owner"])
    r = await client.get(f"/shipments/by-code/{code.lower()}", headers=owner_h)
    assert r.status_code == 200 and r.json()["shipment_id"] == str(world["shipment"].shipment_id)
    assert r.json()["planned_route"]["type"] == "LineString"
    assert (await client.get(f"/shipments/by-code/{code}", headers=await token(client, world["outsider"]))).status_code == 404
    assert (await client.get("/shipments/by-code/NPL-CN-NOPE", headers=owner_h)).status_code == 404


async def test_driver_sees_only_assigned_shipments(client, world):
    driver_h = await token(client, world["driver"])
    owner_h = await token(client, world["owner"])
    other = (await client.post("/shipments", headers=owner_h, json=_body(world["owner"].company_id))).json()
    ids = [s["shipment_id"] for s in (await client.get("/shipments", headers=driver_h)).json()["items"]]
    assert str(world["shipment"].shipment_id) in ids and other["shipment_id"] not in ids
    assert (await client.get(f"/shipments/{other['shipment_id']}", headers=driver_h)).status_code == 404


async def test_unknown_and_malformed_ids(client, world):
    h = await token(client, world["admin"])
    assert (await client.get(f"/shipments/{uuid.uuid4()}", headers=h)).status_code == 404
    assert (await client.get("/shipments/not-a-uuid", headers=h)).status_code == 422
    for path in ("tracking", "track", "alerts"):
        assert (await client.get(f"/shipments/{uuid.uuid4()}/{path}", headers=h)).status_code == 404


# ---------------------------------------------------------------- creation rules

async def test_create_permissions_by_role(client, world):
    owner_h = await token(client, world["owner"])
    agent_h = await token(client, world["agent"])
    driver_h = await token(client, world["driver"])
    own, other, agent_co = world["owner"].company_id, world["outsider"].company_id, world["agent_company"].company_id

    assert (await client.post("/shipments", headers=owner_h, json=_body(other))).status_code == 403
    assert (await client.post("/shipments", headers=driver_h, json=_body(own))).status_code == 403
    # Agents must name themselves as the clearing agent.
    assert (await client.post("/shipments", headers=agent_h, json=_body(own))).status_code == 403
    r = await client.post("/shipments", headers=agent_h, json=_body(own, clearing_agent_id=str(agent_co)))
    assert r.status_code == 201
    # The importer's owner and the agent can both see it.
    sid = r.json()["shipment_id"]
    assert (await client.get(f"/shipments/{sid}", headers=owner_h)).status_code == 200
    assert (await client.get(f"/shipments/{sid}", headers=agent_h)).status_code == 200
    assert (await client.get(f"/shipments/{sid}", headers=await token(client, world["outsider"]))).status_code == 404


async def test_create_reference_validation(client, world):
    admin_h = await token(client, world["admin"])
    agent_co = world["agent_company"].company_id
    # importer must be an importer/exporter company
    assert (await client.post("/shipments", headers=admin_h, json=_body(agent_co))).status_code == 422
    assert (await client.post("/shipments", headers=admin_h, json=_body(uuid.uuid4()))).status_code == 422
    body = _body(world["owner"].company_id, clearing_agent_id=str(uuid.uuid4()))
    assert (await client.post("/shipments", headers=admin_h, json=body)).status_code == 422
    body = _body(world["owner"].company_id, legs=[{"leg_sequence": 1, "device_id": str(uuid.uuid4())}])
    assert (await client.post("/shipments", headers=admin_h, json=body)).status_code == 422


async def test_create_schema_validation(client, world):
    h = await token(client, world["owner"])
    own = world["owner"].company_id
    cases = {
        "duplicate leg sequence": {"legs": [{"leg_sequence": 1}, {"leg_sequence": 1}]},
        "leg ends before start": {"legs": [{"leg_sequence": 1, "started_at": "2026-01-02T00:00:00Z",
                                            "ended_at": "2026-01-01T00:00:00Z"}]},
        "cold chain inverted range": {"cold_chain_enabled": True, "temp_min_c": 8, "temp_max_c": 2},
        "route with one vertex": {"planned_route": {"type": "LineString", "coordinates": [[85.3, 28.1]]}},
        "destination off the globe": {"destination_location": {"latitude": 100, "longitude": 85}},
        "cargo too short": {"cargo_description": "x"},
    }
    for label, extra in cases.items():
        assert (await client.post("/shipments", headers=h, json=_body(own, **extra))).status_code == 422, label


async def test_create_with_route_and_cold_chain_round_trips(client, world):
    h = await token(client, world["owner"])
    route = [[85.378, 28.2775], [85.345, 28.16], [85.291, 27.6615]]
    body = _body(world["owner"].company_id, planned_route={"type": "LineString", "coordinates": route},
                 origin_location={"latitude": 28.2775, "longitude": 85.378},
                 cold_chain_enabled=True, temp_min_c=2, temp_max_c=8, humidity_max_pct=75)
    r = await client.post("/shipments", headers=h, json=body)
    assert r.status_code == 201, r.text
    d = r.json()
    assert d["planned_route"]["coordinates"] == route and d["status"] == "CREATED"
    assert d["origin_location"] == {"latitude": 28.2775, "longitude": 85.378}
    assert (d["cold_chain_enabled"], d["temp_min_c"], d["temp_max_c"], d["humidity_max_pct"]) == (True, 2, 8, 75)
    assert d["legs"] == [] and d["predicted_eta"] is None


# ---------------------------------------------------------------- updates & legs

async def test_update_shipment_fields_and_permissions(client, world):
    sid = world["shipment"].shipment_id
    owner_h = await token(client, world["owner"])
    r = await client.patch(f"/shipments/{sid}", headers=owner_h,
                           json={"pragyapan_patra_no": "PP-2083-RSG-004521", "status": "AT_CUSTOMS"})
    assert r.status_code == 200
    assert r.json()["pragyapan_patra_no"] == "PP-2083-RSG-004521" and r.json()["status"] == "AT_CUSTOMS"
    r = await client.get("/shipments", headers=owner_h, params={"q": "RSG-004521"})
    assert r.json()["total"] == 1

    r = await client.patch(f"/shipments/{sid}", headers=owner_h, json={"planned_route": None, "destination_location": None})
    assert r.status_code == 200 and r.json()["planned_route"] is None and r.json()["destination_location"] is None

    assert (await client.patch(f"/shipments/{sid}", headers=owner_h, json={"clearing_agent_id": str(uuid.uuid4())})).status_code == 422
    assert (await client.patch(f"/shipments/{sid}", headers=owner_h, json={"status": "TELEPORTED"})).status_code == 422
    for who in ("driver", "outsider"):
        r = await client.patch(f"/shipments/{sid}", headers=await token(client, world[who]), json={"cargo_description": "hijack"})
        assert r.status_code in (403, 404), who


async def test_leg_add_update_and_validation(client, world):
    sid = world["shipment"].shipment_id
    device_id = str(world["device"].device_id)  # read before a 409 rollback expires the shared test session
    owner_company = world["owner"].company_id
    h = await token(client, world["owner"])
    r = await client.post(f"/shipments/{sid}/legs", headers=h,
                          json={"leg_sequence": 3, "vehicle_plate_no": "BA 3 KHA 77", "driver_name": "Hari"})
    assert r.status_code == 201
    leg_id = r.json()["leg_id"]
    assert (await client.post(f"/shipments/{sid}/legs", headers=h, json={"leg_sequence": 3})).status_code == 409
    assert (await client.post(f"/shipments/{sid}/legs", headers=h, json={"leg_sequence": 0})).status_code == 422

    start = datetime.now(timezone.utc) - timedelta(hours=1)
    r = await client.patch(f"/shipments/{sid}/legs/{leg_id}", headers=h, json={"started_at": start.isoformat()})
    assert r.status_code == 200 and datetime.fromisoformat(r.json()["started_at"]) == start
    r = await client.patch(f"/shipments/{sid}/legs/{leg_id}", headers=h,
                           json={"ended_at": (start - timedelta(hours=2)).isoformat()})
    assert r.status_code == 422
    r = await client.patch(f"/shipments/{sid}/legs/{leg_id}", headers=h, json={"ended_at": datetime.now(timezone.utc).isoformat()})
    assert r.status_code == 200 and r.json()["ended_at"] is not None

    assert (await client.patch(f"/shipments/{sid}/legs/{uuid.uuid4()}", headers=h, json={"driver_name": "x"})).status_code == 404
    # A leg id belonging to another shipment is not reachable through this one.
    other = (await client.post("/shipments", headers=h, json=_body(owner_company, legs=[{"leg_sequence": 1}]))).json()
    other_leg = other["legs"][0]["leg_id"]
    assert (await client.patch(f"/shipments/{sid}/legs/{other_leg}", headers=h, json={"driver_name": "x"})).status_code == 404
    r = await client.patch(f"/shipments/{sid}/legs/{leg_id}", headers=h, json={"device_id": str(uuid.uuid4())})
    assert r.status_code == 422
    r = await client.patch(f"/shipments/{sid}/legs/{leg_id}", headers=h, json={"device_id": device_id})
    assert r.status_code == 200 and r.json()["device_id"] == device_id


# ---------------------------------------------------------------- tracking, track & ETA

async def test_tracking_before_any_telemetry(client, world):
    h = await token(client, world["owner"])
    snap = (await client.get(f"/shipments/{world['shipment'].shipment_id}/tracking", headers=h)).json()
    assert snap["current_position"] is None and snap["remaining_distance_km"] is None
    assert snap["active_leg_sequence"] == 2 and snap["eta_minutes"] is None
    assert (await client.get(f"/shipments/{world['shipment'].shipment_id}/track", headers=h)).json() == []
    r = await client.post(f"/shipments/{world['shipment'].shipment_id}/eta", headers=h)
    assert r.status_code == 409


async def test_track_history_order_since_and_limit(client, world):
    driver_h = await token(client, world["driver"])
    times = [minutes_ago(60 - 10 * i) for i in range(5)]
    for i, t in enumerate(times):
        r = await client.post("/telemetry", headers=driver_h,
                              json=fix(world["device"], OUTSIDE[0] - 0.002 * i, OUTSIDE[1], t, battery_level=90 - i))
        assert r.status_code == 201
    h = await token(client, world["owner"])
    sid = world["shipment"].shipment_id
    track = (await client.get(f"/shipments/{sid}/track", headers=h)).json()
    assert [datetime.fromisoformat(p["recorded_at"]) for p in track] == times
    assert track[0]["raw_latitude"] == OUTSIDE[0] and track[-1]["battery_level"] == 86

    recent = (await client.get(f"/shipments/{sid}/track", headers=h, params={"since": times[3].isoformat()})).json()
    assert len(recent) == 2
    last2 = (await client.get(f"/shipments/{sid}/track", headers=h, params={"limit": 2})).json()
    assert [p["recorded_at"] for p in last2] == [p["recorded_at"] for p in track[-2:]]
    assert (await client.get(f"/shipments/{sid}/track", headers=h, params={"limit": 0})).status_code == 422


async def test_recompute_eta(client, world):
    driver_h = await token(client, world["driver"])
    for i in range(3):
        await client.post("/telemetry", headers=driver_h,
                          json=fix(world["device"], OUTSIDE[0] - 0.003 * i, OUTSIDE[1] - 0.002 * i, minutes_ago(10 - 2 * i), speed_kmh=25))
    h = await token(client, world["owner"])
    sid = world["shipment"].shipment_id
    r = await client.post(f"/shipments/{sid}/eta", headers=h)
    assert r.status_code == 200, r.text
    eta = r.json()
    assert eta["eta_minutes"] > 0 and eta["remaining_distance_km"] > 40
    assert set(eta["features"]) >= {"remaining_distance_km", "current_speed_kmh", "avg_elevation_grade",
                                    "is_monsoon_season", "customs_clearance_pending_flag"}
    snap = (await client.get(f"/shipments/{sid}/tracking", headers=h)).json()
    assert snap["predicted_eta"] == eta["predicted_eta"] and snap["eta_minutes"] > 0

    # Without a destination or route there is nothing to measure against.
    await client.patch(f"/shipments/{sid}", headers=h, json={"planned_route": None, "destination_location": None})
    assert (await client.post(f"/shipments/{sid}/eta", headers=h)).status_code == 409


async def test_customs_pending_flag_feeds_eta(client, world):
    """While parked in the customs yard the ETA model is told clearance is pending."""
    driver_h = await token(client, world["driver"])
    for i in range(4):
        r = await client.post("/telemetry", headers=driver_h, json=fix(world["device"], *DHUNCHE_YARD, minutes_ago(20 - i)))
    assert r.json()["shipment_status"] == "AT_CUSTOMS"
    eta = (await client.post(f"/shipments/{world['shipment'].shipment_id}/eta", headers=await token(client, world["owner"]))).json()
    assert eta["features"]["customs_clearance_pending_flag"] in (1, True)
