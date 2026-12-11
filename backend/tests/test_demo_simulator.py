"""Demo trip simulator: trip planning, simulated clock, live replay through the pipeline, and the /demo API."""

import asyncio
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from app.api.v1 import demo as demo_api
from app.core.config import settings
from app.models import AlertEvent, AlertEventType, Shipment, ShipmentStatus, TelemetryLog
from app.services import demo_simulator as sim
from app.services.algorithms.geodesy import haversine_m
from scripts.seed_data import CORRIDOR
from tests.support import token

PATH = sim.RoutePath([(lon, lat) for lat, lon in CORRIDOR])
NOW = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)


async def _no_sleep(_: float) -> None:
    await asyncio.sleep(0)


def _shared(session):
    """Session factory handing background runs the test's own (rolled-back) session."""

    @asynccontextmanager
    async def factory():
        yield session

    return factory


# ---------------------------------------------------------------- planning (pure)

def test_route_path_interpolates_projects_and_offsets():
    assert PATH.at(0) == CORRIDOR[0] and PATH.at(PATH.length) == CORRIDOR[-1]
    along, off = PATH.project(*CORRIDOR[4])
    assert off < 1 and abs(along - PATH.cum[4]) < 1
    d = PATH.length / 2
    assert 1450 < haversine_m(*PATH.at(d), *PATH.offset(d, 1500)) < 1550
    assert PATH.project(*PATH.offset(d, 1500))[1] > 1000


def test_plan_has_every_scenario_event():
    sc = sim.Scenario(customs_hold_hours=2, landslide_hours=3)
    fixes = sim.plan_trip(PATH, sc, 60, cold_chain=True, customs_at_m=0.0)
    times = [f.t for f in fixes]
    assert times == sorted(times) and len(set(times)) == len(times)
    assert haversine_m(fixes[-1].lat, fixes[-1].lon, *CORRIDOR[-1]) < 300

    def stopped_hours_near(d_m: float) -> float:
        pts = [f for f in fixes if f.speed_kmh == 0 and haversine_m(f.lat, f.lon, *PATH.at(d_m)) < 200]
        return (pts[-1].t - pts[0].t) / 3600

    assert stopped_hours_near(0) >= 2 - 0.15  # customs hold at the start of the route
    assert stopped_hours_near(PATH.length * 0.45) >= 3 - 0.15  # landslide
    assert max(PATH.project(f.lat, f.lon)[1] for f in fixes) > 1200  # detour
    assert [f.door_open for f in fixes if f.door_open is not None] == [True, True, False]
    assert any(f.temperature_c > 8 for f in fixes) and all(f.temperature_c < 12 for f in fixes)


def test_plan_without_optional_events():
    sc = sim.Scenario(customs_hold_hours=0, route_deviation=False, door_tamper=False, gps_spikes=False)
    fixes = sim.plan_trip(PATH, sc, 60, cold_chain=False, customs_at_m=0.0)
    assert all(f.door_open is None and f.temperature_c is None for f in fixes)
    assert max(PATH.project(f.lat, f.lon)[1] for f in fixes) < 100
    assert sum(f.speed_kmh == 0 for f in fixes) < 20  # only the final parking


def test_step_fits_trip_into_requested_duration():
    sc = sim.Scenario(duration_minutes=5, interval_seconds=2)
    fixes = sim.plan_trip(PATH, sc, sim.moving_step_seconds(PATH, sc), customs_at_m=0.0)
    wall_minutes = len(fixes) * sc.interval_seconds / 60
    assert 4 <= wall_minutes <= 6
    assert sim.moving_step_seconds(PATH, sim.Scenario(duration_minutes=60, interval_seconds=10)) >= 10


def test_simulated_clock_never_runs_ahead_and_meets_wall_clock():
    sc = sim.Scenario(duration_minutes=3, interval_seconds=2)
    fixes = sim.plan_trip(PATH, sc, sim.moving_step_seconds(PATH, sc), customs_at_m=0.0)
    times = sim.timestamps(fixes, 2, NOW)
    for i, at in enumerate(times):
        assert at <= NOW + timedelta(seconds=i * 2)
    assert times[-1] == NOW + timedelta(seconds=(len(fixes) - 1) * 2)
    assert (times[-1] - times[0]).total_seconds() == pytest.approx(fixes[-1].t)
    assert sim.timestamps([], 2, NOW) == []


# ---------------------------------------------------------------- live replay through the pipeline

async def test_live_run_restarts_tracking_and_drives_to_destination(session, redis, world):
    shipment, device = world["shipment"], world["device"]
    stale = AlertEvent(shipment_id=shipment.shipment_id, event_type=AlertEventType.TAMPER_ALERT,
                       occurred_at=datetime.now(timezone.utc) - timedelta(days=3), details={})
    session.add(stale)
    shipment.status = ShipmentStatus.DELIVERED
    await session.flush()
    await redis.set(f"anomaly:state:{shipment.shipment_id}", "{}")

    run = await sim.prepare_live(session, redis, shipment.shipment_id,
                                 sim.Scenario(duration_minutes=1, interval_seconds=0.5, customs_hold_hours=1))
    assert await session.get(AlertEvent, stale.event_id) is None
    assert shipment.status == ShipmentStatus.IN_TRANSIT
    assert not await redis.exists(f"anomaly:state:{shipment.shipment_id}")
    leg = next(leg for leg in await shipment.awaitable_attrs.legs if leg.device_id == device.device_id)
    assert leg.started_at < run.times[0] and leg.ended_at is None
    assert run.speedup > 50 and run.device_identifier == device.device_identifier

    await sim.drive(run, _shared(session), redis, _no_sleep)
    assert run.state == "finished" and run.error is None
    assert run.fixes_sent == run.fixes_total
    assert run.shipment_status == ShipmentStatus.DELIVERED  # the test destination geofence sits on the corridor
    assert {"ENTER_PORT", "EXIT_CUSTOMS", "ARRIVED_DESTINATION"} <= set(run.alerts)
    logs = await session.scalar(select(func.count()).select_from(TelemetryLog).where(TelemetryLog.device_id == device.device_id))
    assert logs == run.fixes_total


async def test_prepare_rejects_shipments_that_cannot_be_driven(session, redis, world):
    shipment = world["shipment"]
    no_route = Shipment(importer_id=shipment.importer_id, tracking_code=f"TST-NR-{uuid.uuid4().hex[:6]}",
                        cargo_description="x", origin_name="a", destination_name="b")
    session.add(no_route)
    await session.flush()
    with pytest.raises(sim.SimulationError, match="planned route"):
        await sim.prepare_live(session, redis, no_route.shipment_id, sim.Scenario())
    with pytest.raises(LookupError):
        await sim.prepare_live(session, redis, uuid.uuid4(), sim.Scenario())
    world["device"].is_active = False
    await session.flush()
    with pytest.raises(sim.SimulationError, match="deactivated"):
        await sim.prepare_live(session, redis, shipment.shipment_id, sim.Scenario())


async def test_failed_run_reports_error(session, redis, world):
    run = await sim.prepare_live(session, redis, world["shipment"].shipment_id, sim.Scenario(duration_minutes=1))
    run.device_identifier = "NO-SUCH-DEVICE"
    await sim.drive(run, _shared(session), redis, _no_sleep)
    assert run.state == "failed" and "NO-SUCH-DEVICE" in run.error and run.finished_at


# ---------------------------------------------------------------- API

@pytest.fixture
def registry(monkeypatch, session):
    reg = sim.SimulatorRegistry(sleep=_no_sleep)
    monkeypatch.setattr(sim, "registry", reg)
    monkeypatch.setattr(demo_api, "session_factory", _shared(session))
    return reg


async def test_api_start_progress_and_list(client, world, registry):
    h = await token(client, world["admin"])
    sid = str(world["shipment"].shipment_id)
    r = await client.post("/demo/simulations", headers=h, json={"shipment_id": sid, "duration_minutes": 1, "interval_seconds": 0.5})
    assert r.status_code == 202, r.text
    body = r.json()
    assert body["state"] == "running" and body["mode"] == "live" and body["fixes_total"] > 30 and body["ends_at"]

    await registry.get(world["shipment"].shipment_id).task
    r = await client.get(f"/demo/simulations/{sid}", headers=h)
    assert r.status_code == 200
    done = r.json()
    assert done["state"] == "finished" and done["progress_pct"] == 100 and done["shipment_status"] == "DELIVERED"
    assert done["alerts"]["ARRIVED_DESTINATION"] == 1
    assert [s["shipment_id"] for s in (await client.get("/demo/simulations", headers=h)).json()] == [sid]


async def test_api_conflict_and_stop(client, world, registry):
    registry.sleep = lambda _: asyncio.sleep(3600)  # keep the first run busy
    h = await token(client, world["admin"])
    body = {"shipment_id": str(world["shipment"].shipment_id)}
    assert (await client.post("/demo/simulations", headers=h, json=body)).status_code == 202
    r = await client.post("/demo/simulations", headers=h, json=body)
    assert r.status_code == 409
    r = await client.delete(f"/demo/simulations/{body['shipment_id']}", headers=h)
    assert r.status_code == 200 and r.json()["state"] == "stopped"


async def test_api_history_trip_creates_delivered_shipment(client, world, registry, session):
    h = await token(client, world["admin"])
    r = await client.post("/demo/history-trips", headers=h,
                          json={"template_shipment_id": str(world["shipment"].shipment_id), "landslide_hours": 0})
    assert r.status_code == 202, r.text
    body = r.json()
    assert body["mode"] == "history" and body["tracking_code"].startswith("SIM-CN-") and body["ends_at"] is None
    await registry.get(uuid.UUID(body["shipment_id"])).task
    created = await session.get(Shipment, uuid.UUID(body["shipment_id"]))
    assert created.status == ShipmentStatus.DELIVERED
    assert created.planned_route is not None


async def test_api_errors_and_permissions(client, world, registry, session, monkeypatch):
    admin = await token(client, world["admin"])
    r = await client.post("/demo/simulations", headers=await token(client, world["owner"]),
                          json={"shipment_id": str(world["shipment"].shipment_id)})
    assert r.status_code == 403
    assert (await client.get("/demo/simulations")).status_code == 401
    r = await client.post("/demo/simulations", headers=admin, json={"shipment_id": str(uuid.uuid4())})
    assert r.status_code == 404
    r = await client.post("/demo/history-trips", headers=admin, json={"template_shipment_id": str(uuid.uuid4())})
    assert r.status_code == 404
    assert (await client.get(f"/demo/simulations/{uuid.uuid4()}", headers=admin)).status_code == 404
    assert (await client.delete(f"/demo/simulations/{uuid.uuid4()}", headers=admin)).status_code == 404
    r = await client.post("/demo/simulations", headers=admin,
                          json={"shipment_id": str(world["shipment"].shipment_id), "duration_minutes": 0.1})
    assert r.status_code == 422

    no_route = Shipment(importer_id=world["shipment"].importer_id, tracking_code=f"TST-NR-{uuid.uuid4().hex[:6]}",
                        cargo_description="x", origin_name="a", destination_name="b")
    session.add(no_route)
    await session.flush()
    for path, key in (("/demo/simulations", "shipment_id"), ("/demo/history-trips", "template_shipment_id")):
        r = await client.post(path, headers=admin, json={key: str(no_route.shipment_id)})
        assert r.status_code == 422 and "planned route" in r.json()["detail"]

    monkeypatch.setattr(settings, "DEMO_SIMULATOR_ENABLED", False)
    r = await client.get("/demo/simulations", headers=admin)
    assert r.status_code == 404 and "disabled" in r.json()["detail"]


async def test_live_eta_is_on_the_real_clock(session, redis, world):
    shipment = world["shipment"]
    run = await sim.prepare_live(session, redis, shipment.shipment_id,
                                 sim.Scenario(duration_minutes=2, interval_seconds=0.5, customs_hold_hours=0))
    run.fixes, run.times = run.fixes[:10], run.times[:10]  # stop early, mid-route
    await sim.drive(run, _shared(session), redis, _no_sleep)
    await session.refresh(shipment)
    assert run.times[-1] < datetime.now(timezone.utc) - timedelta(minutes=30)  # the simulated clock lags
    assert shipment.predicted_eta > datetime.now(timezone.utc) + timedelta(minutes=30)
