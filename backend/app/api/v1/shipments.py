import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select

from app.api.deps import (
    AUTH_ERRORS, NOT_FOUND, CurrentUser, DbSession, RedisClient, commit_or_conflict, not_found, require_roles,
)
from app.models import AlertEvent, AlertEventType, Company, CompanyType, Device, Shipment, ShipmentLeg, ShipmentStatus, User, UserRole
from app.repositories import shipments as repo
from app.schemas.alert import AlertEventRead
from app.schemas.common import Page
from app.schemas.shipment import (
    EtaResponse, LivePosition, ShipmentCreate, ShipmentDetail, ShipmentLegCreate, ShipmentLegRead, ShipmentLegUpdate,
    ShipmentRead, ShipmentTracking, ShipmentUpdate, TrackPoint,
)
from app.services.algorithms.eta_predictor import estimate_avg_grade, get_eta_predictor, is_monsoon_season
from app.services.algorithms.geofence_service import GeofenceService

router = APIRouter(prefix="/shipments", tags=["Shipments"], responses=AUTH_ERRORS)
editors = Depends(require_roles(UserRole.ADMIN, UserRole.SME_OWNER, UserRole.AGENT))

GEOMETRY_FIELDS = {"origin_location", "destination_location", "planned_route"}


async def _check_devices(db, user: User, company_ids: set, device_ids: list) -> None:
    """Non-admins may only assign devices owned by the shipment's importer or clearing agent."""
    for device_id in {d for d in device_ids if d is not None}:
        device = await db.get(Device, device_id)
        if device is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"Device {device_id} does not exist")
        if user.role != UserRole.ADMIN and device.company_id not in company_ids:
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"Device {device.device_identifier} is not owned by a company on this shipment")


async def _get_or_404(db, user: User, shipment_id: uuid.UUID) -> Shipment:
    shipment = await repo.get_scoped(db, user, shipment_id)
    if shipment is None:
        raise not_found("Shipment")
    return shipment


def _apply_geometry(data: dict, body) -> dict:
    for name in GEOMETRY_FIELDS & data.keys():
        value = getattr(body, name)
        data[name] = None if value is None else value.to_wkb()
    return data


@router.get(
    "",
    response_model=Page[ShipmentRead],
    summary="List shipments (dashboard)",
    description="Shipments visible to the caller: importer/agent company shipments, a driver's assigned shipments, "
    "or everything for admins. Newest first.",
)
async def list_shipments(
    user: CurrentUser,
    db: DbSession,
    status_: ShipmentStatus | None = Query(None, alias="status"),
    q: str | None = Query(None, description="Search tracking code, Pragyapan Patra no. or cargo"),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> Page[ShipmentRead]:
    stmt = repo.scoped_select(user)
    if status_:
        stmt = stmt.where(Shipment.status == status_)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(
            Shipment.tracking_code.ilike(like) | Shipment.pragyapan_patra_no.ilike(like) | Shipment.cargo_description.ilike(like)
        )
    total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = (await db.scalars(stmt.order_by(Shipment.created_at.desc()).limit(limit).offset(offset))).all()
    return Page(items=[ShipmentRead.model_validate(r) for r in rows], total=total or 0, limit=limit, offset=offset)


@router.post(
    "",
    response_model=ShipmentDetail,
    status_code=201,
    summary="Create a shipment",
    description="SME owners create shipments for their own company; clearing agents for shipments they clear. "
    "Legs (vehicle hand-overs) may be included or added later.",
    dependencies=[editors],
    responses={409: {"description": "Tracking code exists or a referenced device does not exist"}},
)
async def create_shipment(body: ShipmentCreate, user: CurrentUser, db: DbSession) -> Shipment:
    if user.role == UserRole.SME_OWNER and body.importer_id != user.company_id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "importer_id must be your own company")
    if user.role == UserRole.AGENT and body.clearing_agent_id != user.company_id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "clearing_agent_id must be your own company")
    importer = await db.get(Company, body.importer_id)
    if importer is None or importer.company_type not in (CompanyType.IMPORTER, CompanyType.EXPORTER):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "importer_id must reference an importer/exporter")
    if body.clearing_agent_id and await db.get(Company, body.clearing_agent_id) is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "clearing_agent_id does not exist")

    await _check_devices(db, user, {body.importer_id, body.clearing_agent_id} - {None}, [leg.device_id for leg in body.legs])
    data = _apply_geometry(body.model_dump(exclude={"legs"}), body)
    shipment = Shipment(**data, legs=[ShipmentLeg(**leg.model_dump()) for leg in body.legs])
    db.add(shipment)
    await commit_or_conflict(db, "Tracking code already exists or a referenced device does not exist")
    return shipment


@router.get(
    "/by-code/{tracking_code}",
    response_model=ShipmentDetail,
    summary="Find a shipment by tracking code",
    description="Lookup used by the search bar, e.g. `NPL-CN-2026`.",
    responses=NOT_FOUND,
)
async def get_by_code(tracking_code: str, user: CurrentUser, db: DbSession) -> Shipment:
    stmt = repo.scoped_select(user).where(Shipment.tracking_code == tracking_code.upper())
    shipment = (await db.scalars(stmt)).one_or_none()
    if shipment is None:
        raise not_found("Shipment")
    return shipment


@router.get(
    "/{shipment_id}",
    response_model=ShipmentDetail,
    summary="Shipment detail",
    description="Includes legs and the planned route (GeoJSON LineString) for drawing the corridor on the map.",
    responses=NOT_FOUND,
)
async def get_shipment(shipment_id: uuid.UUID, user: CurrentUser, db: DbSession) -> Shipment:
    return await _get_or_404(db, user, shipment_id)


@router.patch(
    "/{shipment_id}",
    response_model=ShipmentDetail,
    summary="Update a shipment",
    description="E.g. record the Pragyapan Patra number once lodged, or manually override the status.",
    dependencies=[editors],
    responses={**NOT_FOUND, 422: {"description": "Invalid values, e.g. inverted temperature range or unknown clearing agent"}},
)
async def update_shipment(shipment_id: uuid.UUID, body: ShipmentUpdate, user: CurrentUser, db: DbSession) -> Shipment:
    shipment = await _get_or_404(db, user, shipment_id)
    data = _apply_geometry(body.model_dump(exclude_unset=True), body)
    # Validate the merged state before mutating: a partial update may conflict with stored values.
    lo, hi = data.get("temp_min_c", shipment.temp_min_c), data.get("temp_max_c", shipment.temp_max_c)
    if lo is not None and hi is not None and lo >= hi:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "temp_min_c must be lower than temp_max_c")
    if data.get("clearing_agent_id") and await db.get(Company, data["clearing_agent_id"]) is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "clearing_agent_id does not exist")
    for k, v in data.items():
        setattr(shipment, k, v)
    await commit_or_conflict(db, "Referenced company does not exist")
    await db.refresh(shipment)
    return shipment


@router.post(
    "/{shipment_id}/legs",
    response_model=ShipmentLegRead,
    status_code=201,
    summary="Add a leg (vehicle hand-over)",
    description="Assign a vehicle, driver and tracking device to a stage, e.g. leg 2 = Rasuwagadhi customs -> Kathmandu.",
    dependencies=[editors],
    responses={**NOT_FOUND, 409: {"description": "Leg sequence already exists or device unknown"}},
)
async def add_leg(shipment_id: uuid.UUID, body: ShipmentLegCreate, user: CurrentUser, db: DbSession) -> ShipmentLeg:
    shipment = await _get_or_404(db, user, shipment_id)
    await _check_devices(db, user, {shipment.importer_id, shipment.clearing_agent_id} - {None}, [body.device_id])
    leg = ShipmentLeg(shipment_id=shipment_id, **body.model_dump())
    db.add(leg)
    await commit_or_conflict(db, "Leg sequence already exists for this shipment, or device does not exist")
    return leg


@router.patch(
    "/{shipment_id}/legs/{leg_id}",
    response_model=ShipmentLegRead,
    summary="Update a leg",
    description="Start a leg (`started_at`) when the truck departs, end it (`ended_at`) at hand-over, or swap device.",
    dependencies=[editors],
    responses={**NOT_FOUND, 422: {"description": "ended_at before started_at, or unknown device"}},
)
async def update_leg(
    shipment_id: uuid.UUID, leg_id: uuid.UUID, body: ShipmentLegUpdate, user: CurrentUser, db: DbSession
) -> ShipmentLeg:
    shipment = await _get_or_404(db, user, shipment_id)
    leg = await db.get(ShipmentLeg, leg_id)
    if leg is None or leg.shipment_id != shipment_id:
        raise not_found("Leg")
    if body.device_id is not None:
        await _check_devices(db, user, {shipment.importer_id, shipment.clearing_agent_id} - {None}, [body.device_id])
    data = body.model_dump(exclude_unset=True)
    # Validate the merged state before mutating, so a rejected request leaves the leg untouched.
    started, ended = data.get("started_at", leg.started_at), data.get("ended_at", leg.ended_at)
    if started and ended and ended < started:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "ended_at must be after started_at")
    for k, v in data.items():
        setattr(leg, k, v)
    await commit_or_conflict(db, "Device does not exist")
    return leg


@router.get(
    "/{shipment_id}/tracking",
    response_model=ShipmentTracking,
    summary="Live tracking snapshot",
    description="One call for the live map screen: latest filtered position, active leg, remaining distance "
    "(along the planned corridor when available) and the ML-predicted ETA.",
    responses=NOT_FOUND,
)
async def tracking(shipment_id: uuid.UUID, user: CurrentUser, db: DbSession, redis: RedisClient) -> ShipmentTracking:
    shipment = await _get_or_404(db, user, shipment_id)
    last = await repo.latest_position(db, shipment)
    position, remaining_km = None, None
    if last is not None:
        lat, lon = repo.point_latlon(last.filtered_location or last.raw_location)
        position = LivePosition(
            latitude=lat, longitude=lon, speed_kmh=last.speed_kmh, altitude_m=last.altitude_m,
            temperature_c=last.temperature_c, humidity_pct=last.humidity_pct, battery_level=last.battery_level,
            recorded_at=last.recorded_at, device_id=last.device_id,
        )
        remaining_km = (await GeofenceService(db, redis).remaining_distance(shipment, lat, lon)).best_km
    active = next((leg.leg_sequence for leg in shipment.legs if leg.started_at and leg.ended_at is None), None)
    eta_minutes = None
    if shipment.predicted_eta:
        eta_minutes = round(max((shipment.predicted_eta - datetime.now(timezone.utc)).total_seconds() / 60, 0), 1)
    return ShipmentTracking(
        shipment=ShipmentRead.model_validate(shipment),
        current_position=position,
        active_leg_sequence=active,
        remaining_distance_km=None if remaining_km is None else round(remaining_km, 3),
        predicted_eta=shipment.predicted_eta,
        eta_minutes=eta_minutes,
    )


@router.get(
    "/{shipment_id}/track",
    response_model=list[TrackPoint],
    summary="Track history (breadcrumb trail)",
    description="Chronological filtered + raw positions for drawing the travelled path. Raw points let the "
    "UI show the effect of EKF denoising.",
    responses=NOT_FOUND,
)
async def track(
    shipment_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    since: datetime | None = Query(None, description="Only points recorded at/after this time"),
    limit: int = Query(500, ge=1, le=5000, description="Most recent N points"),
) -> list[TrackPoint]:
    shipment = await _get_or_404(db, user, shipment_id)
    out = []
    for log in await repo.track_history(db, shipment, since, limit):
        flat, flon = repo.point_latlon(log.filtered_location or log.raw_location)
        rlat, rlon = repo.point_latlon(log.raw_location)
        out.append(
            TrackPoint(
                latitude=flat, longitude=flon, raw_latitude=rlat, raw_longitude=rlon, speed_kmh=log.speed_kmh,
                altitude_m=log.altitude_m, battery_level=log.battery_level, temperature_c=log.temperature_c,
                humidity_pct=log.humidity_pct, is_offline_sync=log.is_offline_sync,
                recorded_at=log.recorded_at,
            )
        )
    return out


@router.get(
    "/{shipment_id}/alerts",
    response_model=Page[AlertEventRead],
    summary="Shipment timeline / alerts",
    description="Milestones (port entry, customs exit, arrival) and anomalies (long stop, deviation, tamper), newest first.",
    responses=NOT_FOUND,
)
async def shipment_alerts(
    shipment_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    event_type: AlertEventType | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> Page[AlertEventRead]:
    await _get_or_404(db, user, shipment_id)
    stmt = select(AlertEvent).where(AlertEvent.shipment_id == shipment_id)
    if event_type:
        stmt = stmt.where(AlertEvent.event_type == event_type)
    total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = (await db.scalars(stmt.order_by(AlertEvent.occurred_at.desc()).limit(limit).offset(offset))).all()
    return Page(items=[AlertEventRead.model_validate(r) for r in rows], total=total or 0, limit=limit, offset=offset)


@router.post(
    "/{shipment_id}/eta",
    response_model=EtaResponse,
    summary="Recompute ETA now",
    description="Re-runs the XGBoost ETA model from the latest position (ETA is also refreshed on every fix).",
    responses={**NOT_FOUND, 409: {"description": "No position yet, or shipment already delivered"}},
)
async def recompute_eta(shipment_id: uuid.UUID, user: CurrentUser, db: DbSession, redis: RedisClient) -> EtaResponse:
    shipment = await _get_or_404(db, user, shipment_id)
    if shipment.status == ShipmentStatus.DELIVERED:
        raise HTTPException(status.HTTP_409_CONFLICT, "Shipment already delivered")
    last = await repo.latest_position(db, shipment)
    if last is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "No telemetry received for this shipment yet")
    lat, lon = repo.point_latlon(last.filtered_location or last.raw_location)
    remaining = (await GeofenceService(db, redis).remaining_distance(shipment, lat, lon)).best_km
    if remaining is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Shipment has no destination location or planned route")
    now = datetime.now(timezone.utc)
    pred = get_eta_predictor().predict_eta_minutes(
        remaining_distance_km=remaining,
        current_speed_kmh=last.speed_kmh or 0.0,
        avg_elevation_grade=estimate_avg_grade(last.altitude_m, remaining),
        is_monsoon_season=is_monsoon_season(now),
        customs_clearance_pending_flag=await repo.customs_clearance_pending(db, shipment),
        now=now,
    )
    shipment.predicted_eta = pred.predicted_eta
    await db.commit()
    return EtaResponse(
        shipment_id=shipment_id, eta_minutes=round(pred.eta_minutes, 1), predicted_eta=pred.predicted_eta,
        remaining_distance_km=round(remaining, 3), features=pred.features,
    )
