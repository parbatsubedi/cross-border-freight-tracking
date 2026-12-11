"""Demo trip simulator: drives a virtual truck along a shipment's planned route.

The platform is built for clip-on IoT trackers and the driver phone app. For demonstrations
without hardware, this module generates realistic GPS fixes and feeds them through the *real*
:class:`~app.services.tracking_pipeline.TrackingPipeline` (EKF -> map matching -> geofences ->
anomaly detection -> cold chain -> ETA) and the live WebSocket channel, so every screen reacts
exactly as it would to a real device.

Scenario events, each optional:

* **Customs hold** at the first customs yard on the route (``AT_CUSTOMS`` -> ``EXIT_CUSTOMS``).
* **Landslide stop** at 45 % of the route (an unscheduled stop; > 2 h raises ``LONG_STOP_ANOMALY``).
* **Route deviation**: a ~1.5 km detour at 60 % (``ROUTE_DEVIATION``).
* **Container door opened** at 70 % (``TAMPER_ALERT``).
* **Temperature excursion** at 25-30 % on cold-chain shipments (``TEMPERATURE_EXCURSION``).
* **GPS multipath spikes** (2 % of fixes), which the EKF rejects ("Show raw GPS" on the map).

Time compression: a 4-hour trip is played in a few minutes. Fix timestamps follow a *simulated*
clock so speeds, stop durations and the ETA model stay physically consistent. Timestamps may not
lie in the future, so the simulated clock starts in the past and catches up with the wall clock
exactly when the truck arrives (the UI therefore shows "last update: N hours ago" early in a run).
"""

from __future__ import annotations

import asyncio
import logging
import math
import random
import uuid
from collections import Counter
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Literal

from geoalchemy2.shape import to_shape
from redis.asyncio import Redis
from sqlalchemy import delete, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import AlertEvent, Device, DeviceType, Geofence, Shipment, ShipmentLeg, ShipmentStatus, TelemetryLog, ZoneType
from app.schemas.telemetry import TelemetryIn
from app.services.algorithms.geodesy import haversine_m, metres_per_degree
from app.services.tracking_pipeline import TrackingPipeline

logger = logging.getLogger(__name__)

STOP_STEP_S = 540.0  # simulated seconds between fixes while parked (below the EKF's 600 s re-init gap)
SETTLE_STEP_S, SETTLE_FIXES = 45.0, 12  # dense fixes at the start of a stop
MAX_MOVING_STEP_S = 300.0
MIN_MOVING_FIXES = 30
PARK_AT_END_H = 0.25
CUSTOMS_MAX_OFFSET_M = 1000.0  # a customs yard counts as "on the route" within this distance
DEVIATION_PROFILE_M = (400, 900, 1400, 1600, 1600, 1600, 1400, 900, 400)


@dataclass
class Scenario:
    duration_minutes: float = 5.0
    interval_seconds: float = 2.0
    speed_kmh: float = 35.0
    customs_hold_hours: float = 3.0
    landslide_hours: float = 0.0
    route_deviation: bool = True
    door_tamper: bool = True
    temperature_excursion: bool = True
    gps_spikes: bool = True
    seed: int = 1


@dataclass
class PlannedFix:
    lat: float
    lon: float
    speed_kmh: float
    t: float  # simulated seconds since the trip start
    temperature_c: float | None = None
    humidity_pct: float | None = None
    door_open: bool | None = None


class RoutePath:
    """A polyline with arc-length interpolation (coordinates given as GeoJSON ``(lon, lat)``)."""

    def __init__(self, coords: list[tuple[float, float]]):
        self.pts = [(lat, lon) for lon, lat in coords]
        self.cum = [0.0]
        for a, b in zip(self.pts, self.pts[1:]):
            self.cum.append(self.cum[-1] + haversine_m(*a, *b))
        self.length = self.cum[-1]

    def at(self, d: float) -> tuple[float, float]:
        d = min(max(d, 0.0), self.length)
        for i in range(1, len(self.cum)):
            if self.cum[i] >= d:
                seg = self.cum[i] - self.cum[i - 1] or 1.0
                f = (d - self.cum[i - 1]) / seg
                (la, lo), (lb, lob) = self.pts[i - 1], self.pts[i]
                return la + f * (lb - la), lo + f * (lob - lo)
        return self.pts[-1]

    def project(self, lat: float, lon: float) -> tuple[float, float]:
        """``(distance along the route, offset from it)`` in metres of the closest route point."""
        m_lat, m_lon = metres_per_degree(lat)
        best = (0.0, math.inf)
        for i in range(1, len(self.pts)):
            (la, lo), (lb, lob) = self.pts[i - 1], self.pts[i]
            ax, ay = (lo - lon) * m_lon, (la - lat) * m_lat
            bx, by = (lob - lon) * m_lon, (lb - lat) * m_lat
            dx, dy = bx - ax, by - ay
            seg2 = dx * dx + dy * dy
            f = 0.0 if seg2 == 0 else min(max(-(ax * dx + ay * dy) / seg2, 0.0), 1.0)
            off = math.hypot(ax + f * dx, ay + f * dy)
            if off < best[1]:
                best = (self.cum[i - 1] + f * (self.cum[i] - self.cum[i - 1]), off)
        return best

    def offset(self, d: float, metres: float) -> tuple[float, float]:
        """The point ``metres`` to the left of the route at distance ``d``."""
        (la, lo), (lb, lob) = self.at(d - 50), self.at(d + 50)
        lat, lon = self.at(d)
        m_lat, m_lon = metres_per_degree(lat)
        ex, ey = (lob - lo) * m_lon, (lb - la) * m_lat
        norm = math.hypot(ex, ey) or 1.0
        nx, ny = -ey / norm, ex / norm
        return lat + ny * metres / m_lat, lon + nx * metres / m_lon


def noisy(lat: float, lon: float, sigma_m: float, rng: random.Random, spikes: bool = True) -> tuple[float, float]:
    m_lat, m_lon = metres_per_degree(lat)
    if spikes and rng.random() < 0.02:  # canyon-wall multipath spike
        sigma_m *= 25
    return lat + rng.gauss(0, sigma_m) / m_lat, lon + rng.gauss(0, sigma_m) / m_lon


def moving_step_seconds(path: RoutePath, sc: Scenario) -> float:
    """Simulated seconds per moving fix so the whole trip plays in about ``duration_minutes``."""
    stops = [h for h in (sc.customs_hold_hours, sc.landslide_hours, PARK_AT_END_H) if h > 0]
    stop_fixes = sum(SETTLE_FIXES + h * 3600 / STOP_STEP_S for h in stops)
    budget = sc.duration_minutes * 60 / sc.interval_seconds - stop_fixes
    drive_s = path.length / (sc.speed_kmh / 3.6)
    step = drive_s / max(budget, MIN_MOVING_FIXES)
    return min(max(step, sc.interval_seconds, 1.0), MAX_MOVING_STEP_S)


def plan_trip(path: RoutePath, sc: Scenario, step_s: float, cold_chain: bool = False,
              customs_at_m: float | None = None) -> list[PlannedFix]:
    """The full list of fixes for one trip, with simulated time offsets in seconds."""
    rng = random.Random(sc.seed)
    fixes: list[PlannedFix] = []
    t, d = 0.0, 0.0
    customs_done = customs_at_m is None or sc.customs_hold_hours <= 0
    landslide_at = path.length * 0.45
    landslide_done = sc.landslide_hours <= 0
    deviation_at = path.length * 0.60 if sc.route_deviation else None
    deviation_i = 0
    door_at = path.length * 0.70 if sc.door_tamper else None
    door_fixes = 0
    excursion = (path.length * 0.25, path.length * 0.30) if cold_chain and sc.temperature_excursion else None

    def reading() -> tuple[float | None, float | None]:
        if not cold_chain:
            return None, None
        hot = excursion is not None and excursion[0] <= d <= excursion[1]
        return round(5.0 + rng.gauss(0, 0.4) + (4.5 if hot else 0.0), 2), round(60 + rng.gauss(0, 3), 1)

    def stop(hours: float) -> None:
        # Dense fixes first, so the EKF's speed estimate settles to ~0 quickly; then sparse ones.
        nonlocal t
        end = t + hours * 3600
        i = 0
        while i == 0 or t < end:
            lat, lon = noisy(*path.at(d), 6, rng, spikes=False)
            fixes.append(PlannedFix(lat, lon, 0.0, t, *reading()))
            t += SETTLE_STEP_S if i < SETTLE_FIXES else STOP_STEP_S
            i += 1

    while True:
        if not customs_done and d >= customs_at_m:
            d = customs_at_m
            stop(sc.customs_hold_hours)
            customs_done = True
        if not landslide_done and d >= landslide_at:
            stop(sc.landslide_hours)
            landslide_done = True
        if d >= path.length:
            break
        v = max(8.0, rng.gauss(sc.speed_kmh, 6))
        d = min(d + v / 3.6 * step_s, path.length)
        if deviation_at is not None and d >= deviation_at and deviation_i < len(DEVIATION_PROFILE_M):
            base = path.offset(d, DEVIATION_PROFILE_M[deviation_i])
            deviation_i += 1
        else:
            base = path.at(d)
        lat, lon = noisy(*base, 12, rng, spikes=sc.gps_spikes)
        door = None
        if door_at is not None and d >= door_at and door_fixes < 3:
            door = door_fixes < 2  # open for two fixes, then closed again
            door_fixes += 1
        fixes.append(PlannedFix(lat, lon, round(v, 1), t, *reading(), door_open=door))
        t += step_s
    stop(PARK_AT_END_H)  # arrive and park at the destination
    return fixes


def timestamps(fixes: list[PlannedFix], interval_s: float, wall_start: datetime) -> list[datetime]:
    """Simulated timestamps that never run ahead of the wall clock and meet it at the last fix.

    Fix ``i`` is sent at ``wall_start + i * interval_s``; its timestamp is
    ``wall_end - (t_last - t_i)``, which is never later than the send time because simulated time
    runs at least as fast as wall time.
    """
    if not fixes:
        return []
    wall_end = wall_start + timedelta(seconds=(len(fixes) - 1) * interval_s)
    t_last = fixes[-1].t
    return [wall_end - timedelta(seconds=t_last - f.t) for f in fixes]


# --------------------------------------------------------------------------- runtime


SimState = Literal["running", "finished", "stopped", "failed"]


@dataclass
class SimulationRun:
    shipment_id: uuid.UUID
    tracking_code: str
    device_identifier: str
    mode: Literal["live", "history"]
    scenario: Scenario
    fixes: list[PlannedFix]
    times: list[datetime]
    speedup: float
    started_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    state: SimState = "running"
    fixes_sent: int = 0
    shipment_status: ShipmentStatus | None = None
    remaining_distance_km: float | None = None
    alerts: Counter = field(default_factory=Counter)
    finished_at: datetime | None = None
    error: str | None = None
    task: asyncio.Task | None = None

    @property
    def fixes_total(self) -> int:
        return len(self.fixes)

    @property
    def simulated_hours(self) -> float:
        return round((self.fixes[-1].t if self.fixes else 0.0) / 3600, 2)

    @property
    def ends_at(self) -> datetime:
        return self.started_at + timedelta(seconds=self.fixes_total * self.scenario.interval_seconds)


class SimulationError(Exception):
    """The shipment cannot be simulated (no route, no device...). Message is user-facing."""


class SimulationConflict(Exception):
    pass


SessionFactory = Callable[[], AsyncSession] | async_sessionmaker
Sleep = Callable[[float], Awaitable[None]]


def _route(shipment: Shipment) -> RoutePath:
    if shipment.planned_route is None:
        raise SimulationError("Shipment has no planned route to drive along")
    path = RoutePath(list(to_shape(shipment.planned_route).coords))
    if path.length < 1000:
        raise SimulationError("Planned route is shorter than 1 km")
    return path


async def _customs_position(session: AsyncSession, path: RoutePath) -> float | None:
    """Distance along the route of the first active customs yard close to it."""
    yards = (await session.scalars(
        select(Geofence).where(Geofence.is_active.is_(True), Geofence.zone_type == ZoneType.CUSTOMS_YARD)
    )).all()
    best: float | None = None
    for g in yards:
        c = to_shape(g.boundary).centroid
        along, off = path.project(c.y, c.x)
        if off <= CUSTOMS_MAX_OFFSET_M and (best is None or along < best):
            best = along
    return best


async def reset_tracking_state(redis: Redis, shipment_id: uuid.UUID, device_id: uuid.UUID) -> None:
    await redis.delete(
        f"ekf:state:{device_id}", f"mapmatch:trace:{device_id}", f"geofence:state:{shipment_id}",
        f"anomaly:state:{shipment_id}", f"coldchain:state:{shipment_id}",
    )


async def prepare_live(session: AsyncSession, redis: Redis, shipment_id: uuid.UUID, sc: Scenario,
                       now: datetime | None = None) -> SimulationRun:
    """Plan a live replay of ``shipment_id`` and restart its tracking from the beginning of the route.

    The leg that will be driven is the last leg with a device. Its tracking history (telemetry of
    that device during the leg, the shipment's alerts since the previous leg ended) is cleared so
    every run starts clean, the leg is (re)started at the simulated start time, and the shipment
    goes back to ``IN_TRANSIT``. Commits.
    """
    now = now or datetime.now(timezone.utc)
    shipment = await session.get(Shipment, shipment_id)
    if shipment is None:
        raise LookupError(shipment_id)
    path = _route(shipment)
    legs = sorted(await shipment.awaitable_attrs.legs, key=lambda leg: leg.leg_sequence)
    leg = next((leg for leg in reversed(legs) if leg.device_id), None)
    if leg is None:
        raise SimulationError("No leg of this shipment has a tracking device assigned")
    device = await session.get(Device, leg.device_id)
    if not device.is_active:
        raise SimulationError(f"Device {device.device_identifier} is deactivated")

    step = moving_step_seconds(path, sc)
    fixes = plan_trip(path, sc, step, shipment.cold_chain_enabled, await _customs_position(session, path))
    times = timestamps(fixes, sc.interval_seconds, now)
    window_start = times[0] - timedelta(minutes=1)

    previous_end: datetime | None = None
    kept = []  # alerts inside earlier legs belong to them and stay
    for prev in legs[: legs.index(leg)]:
        latest_end = window_start - timedelta(minutes=1)
        prev.ended_at = latest_end if prev.ended_at is None else min(prev.ended_at, latest_end)
        if prev.started_at is None or prev.started_at >= prev.ended_at:
            prev.started_at = prev.ended_at - timedelta(hours=6)
        previous_end = prev.ended_at if previous_end is None else max(previous_end, prev.ended_at)
        kept.append(AlertEvent.occurred_at.between(prev.started_at, prev.ended_at))
    leg.started_at, leg.ended_at = window_start, None

    alerts = delete(AlertEvent).where(AlertEvent.shipment_id == shipment.shipment_id)
    if kept:
        alerts = alerts.where(~or_(*kept))
    await session.execute(alerts)
    await session.execute(delete(TelemetryLog).where(
        TelemetryLog.device_id == device.device_id, TelemetryLog.recorded_at >= (previous_end or window_start)
    ))
    shipment.status, shipment.predicted_eta = ShipmentStatus.IN_TRANSIT, None
    await session.commit()
    await reset_tracking_state(redis, shipment.shipment_id, device.device_id)

    wall_s = len(fixes) * sc.interval_seconds
    return SimulationRun(
        shipment_id=shipment.shipment_id, tracking_code=shipment.tracking_code,
        device_identifier=device.device_identifier, mode="live", scenario=sc, fixes=fixes, times=times,
        speedup=round(fixes[-1].t / wall_s, 1) if wall_s else 1.0, started_at=now,
    )


async def prepare_history(session: AsyncSession, template_id: uuid.UUID, sc: Scenario,
                          now: datetime | None = None) -> SimulationRun:
    """Create a new shipment copying ``template_id``'s route and plan a finished trip in the past.

    Delivered past trips feed the analytics page (DBSCAN stop hotspots, customs dwell) and
    ``train_models --with-history``. Commits.
    """
    now = now or datetime.now(timezone.utc)
    template = await session.get(Shipment, template_id)
    if template is None:
        raise LookupError(template_id)
    path = _route(template)
    step = 60.0
    fixes = plan_trip(path, sc, step, template.cold_chain_enabled, await _customs_position(session, path))
    start = now - timedelta(hours=2) - timedelta(seconds=fixes[-1].t)
    times = [start + timedelta(seconds=f.t) for f in fixes]

    tag = uuid.uuid4().hex[:6].upper()
    device = Device(device_identifier=f"SIM-{tag}", device_type=DeviceType.IOT_TRACKER, company_id=template.importer_id)
    session.add(device)
    await session.flush()
    shipment = Shipment(
        importer_id=template.importer_id, clearing_agent_id=template.clearing_agent_id,
        tracking_code=f"SIM-CN-{tag}", cargo_description=f"Simulated past trip ({template.tracking_code} route)",
        origin_name=template.origin_name, destination_name=template.destination_name,
        origin_location=template.origin_location, destination_location=template.destination_location,
        planned_route=template.planned_route, status=ShipmentStatus.IN_TRANSIT,
        cold_chain_enabled=template.cold_chain_enabled, temp_min_c=template.temp_min_c,
        temp_max_c=template.temp_max_c, humidity_max_pct=template.humidity_max_pct,
        legs=[ShipmentLeg(leg_sequence=1, device_id=device.device_id, vehicle_plate_no=f"BA 9 KHA {tag[:4]}",
                          driver_name="Simulated Driver", started_at=times[0] - timedelta(minutes=1))],
    )
    session.add(shipment)
    await session.commit()
    return SimulationRun(
        shipment_id=shipment.shipment_id, tracking_code=shipment.tracking_code,
        device_identifier=device.device_identifier, mode="history", scenario=sc, fixes=fixes, times=times,
        speedup=0.0, started_at=now,
    )


def _telemetry(run: SimulationRun, i: int) -> TelemetryIn:
    f, at = run.fixes[i], run.times[i]
    return TelemetryIn(
        device_identifier=run.device_identifier, latitude=f.lat, longitude=f.lon, recorded_at=at,
        speed_kmh=f.speed_kmh, accuracy_m=12, battery_level=max(20, 95 - i * 60 // max(run.fixes_total, 1)),
        door_open=f.door_open, temperature_c=f.temperature_c, humidity_pct=f.humidity_pct,
        is_offline_sync=run.mode == "history",
    )


async def drive(run: SimulationRun, session_factory: SessionFactory, redis: Redis, sleep: Sleep = asyncio.sleep) -> None:
    """Send the planned fixes through the tracking pipeline, pacing live runs at ``interval_seconds``."""
    loop = asyncio.get_running_loop()
    t0 = loop.time()
    try:
        for i in range(run.fixes_sent, run.fixes_total):
            if run.mode == "live":
                await sleep(max(0.0, t0 + i * run.scenario.interval_seconds - loop.time()))
            async with session_factory() as session:
                pipeline = TrackingPipeline(session, redis)
                result = await pipeline.ingest(_telemetry(run, i))
                if run.mode == "live" and result.predicted_eta is not None and result.shipment_id is not None:
                    # The model predicts on the simulated clock, which lags real time; shift the ETA so the
                    # page shows the real-world trip time still to go ("ETA 1 h 40 min"), not 0 min.
                    result.predicted_eta += datetime.now(timezone.utc) - run.times[i]
                    await session.execute(
                        update(Shipment).where(Shipment.shipment_id == result.shipment_id).values(predicted_eta=result.predicted_eta)
                    )
                await session.commit()
                await pipeline.publish(result)
            run.fixes_sent = i + 1
            if result.shipment_id is not None:  # None once the leg has ended at the destination
                run.shipment_status = result.shipment_status
                run.remaining_distance_km = result.remaining_distance_km
            run.alerts.update(a.event_type.value for a in result.alerts)
        run.state = "finished"
    except asyncio.CancelledError:
        run.state = "stopped"
        raise
    except Exception as exc:  # noqa: BLE001 - report to the UI instead of dying silently
        logger.exception("simulation of %s failed", run.tracking_code)
        run.state, run.error = "failed", str(exc)
    finally:
        run.finished_at = datetime.now(timezone.utc)


class SimulatorRegistry:
    """In-process registry of simulations (one per shipment). Runs end when the backend restarts."""

    def __init__(self, sleep: Sleep = asyncio.sleep) -> None:
        self.runs: dict[uuid.UUID, SimulationRun] = {}
        self.sleep = sleep

    def get(self, shipment_id: uuid.UUID) -> SimulationRun | None:
        return self.runs.get(shipment_id)

    def list(self) -> list[SimulationRun]:
        return sorted(self.runs.values(), key=lambda r: r.started_at, reverse=True)

    def ensure_idle(self, shipment_id: uuid.UUID) -> None:
        run = self.runs.get(shipment_id)
        if run is not None and run.state == "running":
            raise SimulationConflict(shipment_id)

    def launch(self, run: SimulationRun, session_factory: SessionFactory, redis: Redis) -> SimulationRun:
        self.ensure_idle(run.shipment_id)
        self.runs[run.shipment_id] = run
        run.task = asyncio.create_task(drive(run, session_factory, redis, self.sleep), name=f"simulate-{run.tracking_code}")
        return run

    async def stop(self, shipment_id: uuid.UUID) -> SimulationRun | None:
        run = self.runs.get(shipment_id)
        if run is not None and run.task is not None and not run.task.done():
            run.task.cancel()
            try:
                await run.task
            except asyncio.CancelledError:
                pass
        return run

    async def stop_all(self) -> None:
        for shipment_id in list(self.runs):
            await self.stop(shipment_id)


registry = SimulatorRegistry()
