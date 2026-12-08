from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query
from geoalchemy2.shape import to_shape
from sqlalchemy import func, or_, select

from app.api.deps import AUTH_ERRORS, CurrentUser, DbSession, RedisClient, require_roles
from app.models import AlertEvent, AlertEventType, Geofence, Shipment, ShipmentLeg, ShipmentStatus, TelemetryLog, UserRole, ZoneType
from app.repositories.shipments import scope_clause
from app.schemas.analytics import CustomsDwell, StopHotspot, StopHotspotsResponse, SummaryResponse
from app.services.algorithms.geofence_service import GeofenceService
from app.services.algorithms.stop_clustering import StopPoint, cluster_stops
from app.services.analytics import GateEvent, customs_dwell_stats

router = APIRouter(
    prefix="/analytics",
    tags=["Analytics"],
    responses=AUTH_ERRORS,
    dependencies=[Depends(require_roles(UserRole.ADMIN, UserRole.SME_OWNER, UserRole.AGENT))],
)
MAX_POINTS = 50_000


@router.get(
    "/summary",
    response_model=SummaryResponse,
    summary="Dashboard KPIs",
    description="Shipment counts by status, alert counts in the last 24 h by type, and devices reporting recently.",
)
async def summary(user: CurrentUser, db: DbSession) -> SummaryResponse:
    scope = scope_clause(user)
    rows = (await db.execute(select(Shipment.status, func.count()).where(scope).group_by(Shipment.status))).all()
    by_status = {s: 0 for s in ShipmentStatus} | {s: n for s, n in rows}
    cold = await db.scalar(select(func.count()).select_from(Shipment).where(scope, Shipment.cold_chain_enabled.is_(True)))
    since = datetime.now(timezone.utc) - timedelta(hours=24)
    alert_rows = (
        await db.execute(
            select(AlertEvent.event_type, func.count())
            .join(Shipment, Shipment.shipment_id == AlertEvent.shipment_id)
            .where(scope, AlertEvent.occurred_at >= since)
            .group_by(AlertEvent.event_type)
        )
    ).all()
    reporting = await db.scalar(
        select(func.count(func.distinct(TelemetryLog.device_id)))
        .join(ShipmentLeg, ShipmentLeg.device_id == TelemetryLog.device_id)
        .join(Shipment, Shipment.shipment_id == ShipmentLeg.shipment_id)
        .where(scope, TelemetryLog.received_at >= datetime.now(timezone.utc) - timedelta(hours=1))
    )
    return SummaryResponse(
        shipments_by_status=by_status,
        active_shipments=by_status[ShipmentStatus.CREATED] + by_status[ShipmentStatus.IN_TRANSIT] + by_status[ShipmentStatus.AT_CUSTOMS],
        cold_chain_shipments=cold or 0,
        alerts_last_24h={t: n for t, n in alert_rows},
        devices_reporting_last_hour=reporting or 0,
    )


@router.get(
    "/stop-hotspots",
    response_model=StopHotspotsResponse,
    summary="Stop hotspots (DBSCAN)",
    description="Clusters stopped fixes of your shipments with DBSCAN (haversine metric). Hotspots outside any "
    "geofence are unscheduled bottlenecks such as landslide zones or check-posts. Draw them as circles on the map.",
)
async def stop_hotspots(
    user: CurrentUser,
    db: DbSession,
    redis: RedisClient,
    since: datetime | None = Query(None, description="Only fixes recorded at/after this time (default: 90 days)"),
    eps_m: float = Query(150.0, ge=20, le=2000, description="DBSCAN neighbourhood radius in metres"),
    min_samples: int = Query(5, ge=2, le=500, description="Minimum stopped fixes to form a hotspot"),
    max_speed_kmh: float = Query(3.0, ge=0, le=10, description="A fix counts as stopped below this speed"),
) -> StopHotspotsResponse:
    since = since or datetime.now(timezone.utc) - timedelta(days=90)
    stmt = (
        select(TelemetryLog.filtered_location, TelemetryLog.raw_location, TelemetryLog.recorded_at,
               TelemetryLog.device_id, ShipmentLeg.shipment_id)
        .join(ShipmentLeg, ShipmentLeg.device_id == TelemetryLog.device_id)
        .join(Shipment, Shipment.shipment_id == ShipmentLeg.shipment_id)
        .where(
            scope_clause(user),
            TelemetryLog.recorded_at >= since,
            TelemetryLog.speed_kmh < max_speed_kmh,
            ShipmentLeg.started_at.is_not(None),
            TelemetryLog.recorded_at >= ShipmentLeg.started_at,
            or_(ShipmentLeg.ended_at.is_(None), TelemetryLog.recorded_at <= ShipmentLeg.ended_at),
        )
        .order_by(TelemetryLog.recorded_at.desc())
        .limit(MAX_POINTS)
    )
    points = []
    for filtered, raw, recorded_at, device_id, shipment_id in (await db.execute(stmt)).all():
        shp = to_shape(filtered if filtered is not None else raw)
        points.append(StopPoint(shp.y, shp.x, recorded_at, device_id, shipment_id))

    geo = GeofenceService(db, redis)
    hotspots = []
    for c in cluster_stops(points, eps_m=eps_m, min_samples=min_samples):
        inside = await geo.containing(c.latitude, c.longitude)
        hotspots.append(
            StopHotspot(
                latitude=c.latitude, longitude=c.longitude, radius_m=round(c.radius_m, 1), n_points=c.n_points,
                n_shipments=c.n_shipments, total_dwell_minutes=round(c.total_dwell_minutes, 1),
                first_seen=c.first_seen, last_seen=c.last_seen,
                geofence_name=inside[0].name if inside else None, sanctioned=bool(inside),
            )
        )
    return StopHotspotsResponse(eps_m=eps_m, min_samples=min_samples, points_analysed=len(points), hotspots=hotspots)


@router.get(
    "/customs-dwell",
    response_model=list[CustomsDwell],
    summary="Customs clearance dwell times",
    description="Time between entering a customs yard and leaving it, per yard (mean, median, P90, max), from "
    "geofence milestones of your shipments. Empirical input for the customs-delay model.",
)
async def customs_dwell(
    user: CurrentUser,
    db: DbSession,
    since: datetime | None = Query(None, description="Only events at/after this time (default: 365 days)"),
) -> list[CustomsDwell]:
    since = since or datetime.now(timezone.utc) - timedelta(days=365)
    stmt = (
        select(AlertEvent.shipment_id, AlertEvent.geofence_id, Geofence.name, AlertEvent.event_type, AlertEvent.occurred_at)
        .join(Geofence, Geofence.geofence_id == AlertEvent.geofence_id)
        .join(Shipment, Shipment.shipment_id == AlertEvent.shipment_id)
        .where(
            scope_clause(user),
            Geofence.zone_type == ZoneType.CUSTOMS_YARD,
            AlertEvent.event_type.in_([AlertEventType.ENTER_PORT, AlertEventType.EXIT_CUSTOMS]),
            AlertEvent.occurred_at >= since,
        )
    )
    events = [
        GateEvent(sid, gid, name, "enter" if et == AlertEventType.ENTER_PORT else "exit", at)
        for sid, gid, name, et, at in (await db.execute(stmt)).all()
    ]
    return [CustomsDwell(**vars(s)) for s in customs_dwell_stats(events)]
