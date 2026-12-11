import uuid

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import AUTH_ERRORS, DbSession, RedisClient, not_found, require_roles
from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.models import UserRole
from app.schemas.demo import HistoryTripStart, SimulationStart, SimulationStatus
from app.services import demo_simulator as sim


def _enabled() -> None:
    if not settings.DEMO_SIMULATOR_ENABLED:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "The demo simulator is disabled (DEMO_SIMULATOR_ENABLED=false)")


router = APIRouter(
    prefix="/demo",
    tags=["Demo simulator"],
    responses={**AUTH_ERRORS, 404: {"description": "Shipment or simulation not found, or the simulator is disabled"}},
    dependencies=[Depends(require_roles(UserRole.ADMIN)), Depends(_enabled)],
)

# Indirection so tests can swap the session factory used by background runs.
session_factory = AsyncSessionLocal


def _status(run: sim.SimulationRun) -> SimulationStatus:
    return SimulationStatus(
        shipment_id=run.shipment_id, tracking_code=run.tracking_code, device_identifier=run.device_identifier,
        mode=run.mode, state=run.state, fixes_sent=run.fixes_sent, fixes_total=run.fixes_total,
        progress_pct=round(100 * run.fixes_sent / run.fixes_total, 1) if run.fixes_total else 0.0,
        speedup=run.speedup, simulated_hours=run.simulated_hours, started_at=run.started_at,
        ends_at=run.ends_at if run.mode == "live" else None, finished_at=run.finished_at,
        shipment_status=run.shipment_status, remaining_distance_km=run.remaining_distance_km,
        alerts=dict(run.alerts), error=run.error,
    )


def _scenario(body, **extra) -> sim.Scenario:
    return sim.Scenario(
        customs_hold_hours=body.customs_hold_hours, landslide_hours=body.landslide_hours,
        route_deviation=body.route_deviation, door_tamper=body.door_tamper,
        temperature_excursion=body.temperature_excursion, gps_spikes=body.gps_spikes,
        speed_kmh=body.speed_kmh, seed=body.seed, **extra,
    )


@router.get(
    "/simulations",
    response_model=list[SimulationStatus],
    summary="List demo simulations",
    description="Simulations started since the backend last restarted (running ones first by start time).",
)
async def list_simulations() -> list[SimulationStatus]:
    return [_status(r) for r in sim.registry.list()]


@router.post(
    "/simulations",
    response_model=SimulationStatus,
    status_code=202,
    summary="Start a live simulated trip",
    description=(
        "For demonstrations without a GPS tracker. Drives a virtual truck along the shipment's planned route, "
        "sending a fix every `interval_seconds` through the real tracking pipeline, so the map, alerts, ETA and "
        "WebSockets behave exactly as with a real device. The whole trip, including the customs hold and other "
        "scenario events, is compressed into about `duration_minutes`.\n\n"
        "**Restarts the shipment's tracking:** the last leg with a device is restarted, its earlier telemetry and "
        "the shipment's alerts since the previous leg are deleted, and the status returns to `IN_TRANSIT`."
    ),
    responses={
        409: {"description": "A simulation is already running for this shipment"},
        422: {"description": "Shipment has no planned route or no leg with an active device"},
    },
)
async def start_simulation(body: SimulationStart, db: DbSession, redis: RedisClient) -> SimulationStatus:
    try:
        sim.registry.ensure_idle(body.shipment_id)
        run = await sim.prepare_live(
            db, redis, body.shipment_id,
            _scenario(body, duration_minutes=body.duration_minutes, interval_seconds=body.interval_seconds),
        )
        return _status(sim.registry.launch(run, session_factory, redis))
    except LookupError as exc:
        raise not_found("Shipment") from exc
    except sim.SimulationConflict as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, "A simulation is already running for this shipment") from exc
    except sim.SimulationError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc


@router.post(
    "/history-trips",
    response_model=SimulationStatus,
    status_code=202,
    summary="Generate a delivered past trip",
    description=(
        "Creates a new `SIM-CN-…` shipment on the template's route and replays a complete trip that ended two "
        "hours ago (with a customs hold and, by default, a landslide stop). Fixes are processed as offline sync, "
        "as fast as possible. Past trips feed the Analytics page (stop hotspots, customs dwell) and "
        "`train_models --with-history`."
    ),
    responses={422: {"description": "Template shipment has no planned route"}},
)
async def start_history_trip(body: HistoryTripStart, db: DbSession, redis: RedisClient) -> SimulationStatus:
    try:
        run = await sim.prepare_history(db, body.template_shipment_id, _scenario(body))
    except LookupError as exc:
        raise not_found("Template shipment") from exc
    except sim.SimulationError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
    return _status(sim.registry.launch(run, session_factory, redis))


@router.get(
    "/simulations/{shipment_id}",
    response_model=SimulationStatus,
    summary="Simulation progress",
    description="Progress of the latest simulation of a shipment; poll it every few seconds while it runs.",
)
async def get_simulation(shipment_id: uuid.UUID) -> SimulationStatus:
    run = sim.registry.get(shipment_id)
    if run is None:
        raise not_found("Simulation")
    return _status(run)


@router.delete(
    "/simulations/{shipment_id}",
    response_model=SimulationStatus,
    summary="Stop a simulation",
    description="Stops the truck where it is. Data sent so far stays; start again to replay from the origin.",
)
async def stop_simulation(shipment_id: uuid.UUID) -> SimulationStatus:
    run = await sim.registry.stop(shipment_id)
    if run is None:
        raise not_found("Simulation")
    return _status(run)
