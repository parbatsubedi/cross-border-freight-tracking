"""Telemetry ingestion end to end: validation, access rules, offline batches, delivery and live publishing."""

import asyncio
import json
import uuid

from app.core.config import settings
from app.models import Device, DeviceType
from app.services.tracking_pipeline import LIVE_CHANNEL
from tests.support import DHUNCHE_YARD, OUTSIDE, TEST_DESTINATION, fix, minutes_ago, token

DEVICE_KEY = {"X-Device-Key": settings.DEVICE_INGEST_KEY}


async def test_fix_validation(client, world):
    h = await token(client, world["driver"])
    dev = world["device"]
    cases = {
        "latitude": fix(dev, 95.0, 85.3),
        "longitude": fix(dev, 28.1, 190.0),
        "future": fix(dev, *OUTSIDE, minutes_ago(-30)),
        "speed": fix(dev, *OUTSIDE, speed_kmh=500),
        "battery": fix(dev, *OUTSIDE, battery_level=101),
        "accuracy": fix(dev, *OUTSIDE, accuracy_m=0),
        "humidity": fix(dev, *OUTSIDE, humidity_pct=120),
        "identifier": fix(dev, *OUTSIDE, device_identifier="x"),
    }
    for label, payload in cases.items():
        assert (await client.post("/telemetry", headers=h, json=payload)).status_code == 422, label
    no_time = fix(dev, *OUTSIDE)
    del no_time["recorded_at"]
    assert (await client.post("/telemetry", headers=h, json=no_time)).status_code == 422


async def test_naive_timestamp_treated_as_utc(client, world):
    h = await token(client, world["driver"])
    t = minutes_ago(3)
    payload = fix(world["device"], *OUTSIDE, t)
    payload["recorded_at"] = t.replace(tzinfo=None).isoformat()
    assert (await client.post("/telemetry", headers=h, json=payload)).status_code == 201
    track = (await client.get(f"/shipments/{world['shipment'].shipment_id}/track", headers=h)).json()
    assert track[-1]["recorded_at"].endswith(("Z", "+00:00"))


async def test_caller_rules(client, world):
    payload = fix(world["device"], *OUTSIDE)
    assert (await client.post("/telemetry", json=payload, headers={"X-Device-Key": "wrong"})).status_code == 401
    assert (await client.post("/telemetry", json=payload, headers={"Authorization": "Bearer junk"})).status_code == 401
    for who in ("agent", "outsider"):
        assert (await client.post("/telemetry", json=payload, headers=await token(client, world[who]))).status_code == 403
    # Admins and trackers are not bound to a driver assignment.
    assert (await client.post("/telemetry", json=payload, headers=await token(client, world["admin"]))).status_code == 201
    assert (await client.post("/telemetry", json=fix(world["device"], *OUTSIDE, minutes_ago(1)), headers=DEVICE_KEY)).status_code == 201


async def test_driver_cannot_report_outside_leg_window(client, world):
    """The leg started 3 h ago: a fix from 5 h ago is not covered by the driver's assignment."""
    h = await token(client, world["driver"])
    r = await client.post("/telemetry", headers=h, json=fix(world["device"], *OUTSIDE, minutes_ago(300)))
    assert r.status_code == 403


async def test_unassigned_device_is_logged_without_shipment(client, world, session):
    loose = Device(device_identifier=f"LOOSE-{uuid.uuid4().hex[:6]}", device_type=DeviceType.IOT_TRACKER)
    session.add(loose)
    await session.flush()
    r = await client.post("/telemetry", headers=DEVICE_KEY, json=fix(loose, *OUTSIDE))
    assert r.status_code == 201
    body = r.json()
    assert body["shipment_id"] is None and body["alerts"] == [] and body["predicted_eta"] is None
    assert body["log_id"] > 0


async def test_gps_outlier_rejected_but_logged(client, world):
    h = await token(client, world["driver"])
    dev = world["device"]
    for i in range(4):
        r = await client.post("/telemetry", headers=h, json=fix(dev, OUTSIDE[0] - 0.0005 * i, OUTSIDE[1], minutes_ago(10 - i)))
        assert r.json()["gps_outlier_rejected"] is False
    # A 30 km jump one minute later is physically impossible for a truck.
    r = await client.post("/telemetry", headers=h, json=fix(dev, OUTSIDE[0] - 0.3, OUTSIDE[1], minutes_ago(5)))
    body = r.json()
    assert r.status_code == 201 and body["gps_outlier_rejected"] is True
    assert abs(body["filtered_latitude"] - OUTSIDE[0]) < 0.01  # filtered position stays on the real track
    track = (await client.get(f"/shipments/{world['shipment'].shipment_id}/track", headers=h)).json()
    assert len(track) == 5 and abs(track[-1]["raw_latitude"] - (OUTSIDE[0] - 0.3)) < 1e-9


async def test_offline_batch_is_replayed_in_time_order(client, world):
    h = await token(client, world["driver"])
    dev = world["device"]
    # Out of coverage in the yard: points arrive shuffled.
    times = [minutes_ago(40 - i) for i in range(5)]
    points = [fix(dev, *DHUNCHE_YARD, t, is_offline_sync=True) for t in times]
    points = [fix(dev, *OUTSIDE, minutes_ago(45), is_offline_sync=True)] + points[::-1]
    r = await client.post("/telemetry/batch", headers=h, json={"points": points})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["processed"] == 6
    assert body["results"][-1]["shipment_status"] == "AT_CUSTOMS"
    alerts = [a["event_type"] for res in body["results"] for a in res["alerts"]]
    assert alerts.count("ENTER_PORT") == 1

    track = (await client.get(f"/shipments/{world['shipment'].shipment_id}/track", headers=h)).json()
    assert all(p["is_offline_sync"] for p in track)
    recorded = [p["recorded_at"] for p in track]
    assert recorded == sorted(recorded)


async def test_batch_limits_and_atomicity(client, world):
    h = await token(client, world["driver"])
    assert (await client.post("/telemetry/batch", headers=h, json={"points": []})).status_code == 422
    too_many = [fix(world["device"], *OUTSIDE, minutes_ago(i / 10)) for i in range(1001)]
    assert (await client.post("/telemetry/batch", headers=h, json={"points": too_many})).status_code == 422
    # One unknown device rejects the whole batch.
    good = fix(world["device"], *OUTSIDE, minutes_ago(2))
    bad = {**fix(world["device"], *OUTSIDE, minutes_ago(1)), "device_identifier": "NOPE-NOPE"}
    assert (await client.post("/telemetry/batch", headers=DEVICE_KEY, json={"points": [good, bad]})).status_code == 404


async def test_arrival_delivers_shipment_and_stops_eta(client, world):
    h = await token(client, world["driver"])
    dev = world["device"]
    await client.post("/telemetry", headers=h, json=fix(dev, *OUTSIDE, minutes_ago(30), speed_kmh=30))
    statuses, alerts = [], []
    for i in range(4):
        r = await client.post("/telemetry", headers=h, json=fix(dev, *TEST_DESTINATION, minutes_ago(10 - i)))
        assert r.status_code == 201
        statuses.append(r.json()["shipment_status"])
        alerts += [a["event_type"] for a in r.json()["alerts"]]
        if statuses[-1] == "DELIVERED":
            break
    assert statuses[-1] == "DELIVERED" and "ARRIVED_DESTINATION" in alerts
    assert r.json()["predicted_eta"] is None

    owner_h = await token(client, world["owner"])
    sid = world["shipment"].shipment_id
    # Delivery closes the active leg, so the trip is over for the driver...
    legs = (await client.get(f"/shipments/{sid}", headers=owner_h)).json()["legs"]
    assert all(leg["ended_at"] for leg in legs if leg["started_at"])
    assert (await client.post("/telemetry", headers=h, json=fix(dev, *OUTSIDE, minutes_ago(2)))).status_code == 403
    # ...and later tracker fixes are logged without touching the delivered shipment.
    r = await client.post("/telemetry", headers=DEVICE_KEY, json=fix(dev, *OUTSIDE, minutes_ago(1)))
    assert r.status_code == 201 and r.json()["shipment_id"] is None and r.json()["alerts"] == []
    assert (await client.post(f"/shipments/{sid}/eta", headers=owner_h)).status_code == 409
    snap = (await client.get(f"/shipments/{sid}/tracking", headers=owner_h)).json()
    assert snap["shipment"]["status"] == "DELIVERED" and snap["eta_minutes"] is None


async def test_door_open_raises_tamper_alert(client, world):
    h = await token(client, world["driver"])
    r = await client.post("/telemetry", headers=h, json=fix(world["device"], *OUTSIDE, minutes_ago(1), door_open=True))
    assert r.status_code == 201
    assert "TAMPER_ALERT" in [a["event_type"] for a in r.json()["alerts"]]


async def test_route_deviation_alert(client, world):
    h = await token(client, world["driver"])
    # ~3 km east of the corridor, approached gradually so the EKF accepts it.
    lat, lon = OUTSIDE
    alerts = []
    for i in range(8):
        r = await client.post("/telemetry", headers=h,
                              json=fix(world["device"], lat, lon + 0.004 * i, minutes_ago(40 - 3 * i), speed_kmh=15))
        alerts += [a for a in r.json()["alerts"] if a["event_type"] == "ROUTE_DEVIATION"]
    assert alerts and alerts[0]["details"]["route_offset_m"] > settings.ROUTE_DEVIATION_THRESHOLD_M


async def test_fix_is_published_to_live_channel(client, world, redis):
    sid = world["shipment"].shipment_id
    pubsub = redis.pubsub()
    await pubsub.subscribe(LIVE_CHANNEL.format(shipment_id=sid))
    await pubsub.get_message(timeout=1)  # subscribe confirmation

    h = await token(client, world["driver"])
    r = await client.post("/telemetry", headers=h, json=fix(world["device"], *OUTSIDE, minutes_ago(1)))
    assert r.status_code == 201

    msg = None
    for _ in range(20):
        msg = await pubsub.get_message(ignore_subscribe_messages=True, timeout=0.5)
        if msg:
            break
        await asyncio.sleep(0.05)
    await pubsub.aclose()
    assert msg is not None
    payload = json.loads(msg["data"])
    assert payload["type"] == "position" and payload["shipment_id"] == str(sid)
    assert payload["log_id"] == r.json()["log_id"]


async def test_out_of_order_fix_does_not_move_state(client, world):
    h = await token(client, world["driver"])
    dev = world["device"]
    for i in range(4):
        r = await client.post("/telemetry", headers=h, json=fix(dev, *DHUNCHE_YARD, minutes_ago(20 - i)))
    assert r.json()["shipment_status"] == "AT_CUSTOMS"
    # A late fix from before the yard visit must not trigger an exit.
    r = await client.post("/telemetry", headers=h, json=fix(dev, *OUTSIDE, minutes_ago(60)))
    assert r.status_code == 201
    assert r.json()["shipment_status"] == "AT_CUSTOMS" and r.json()["alerts"] == []


async def test_live_publish_failure_does_not_lose_the_fix(client, world, redis, monkeypatch):
    async def boom(*_a, **_k):
        raise ConnectionError("pub/sub down")

    monkeypatch.setattr(redis, "publish", boom)
    h = await token(client, world["driver"])
    r = await client.post("/telemetry", headers=h, json=fix(world["device"], *OUTSIDE, minutes_ago(1)))
    assert r.status_code == 201
    track = (await client.get(f"/shipments/{world['shipment'].shipment_id}/track", headers=h)).json()
    assert len(track) == 1
