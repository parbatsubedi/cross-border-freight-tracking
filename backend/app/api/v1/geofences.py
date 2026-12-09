import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select

from app.api.deps import AUTH_ERRORS, NOT_FOUND, CurrentUser, DbSession, RedisClient, commit_or_conflict, not_found, require_roles
from app.models import Geofence, UserRole, ZoneType
from app.schemas.geofence import GeofenceCheckResult, GeofenceCreate, GeofenceRead, GeofenceUpdate
from app.services.algorithms.geofence_service import GeofenceService

router = APIRouter(prefix="/geofences", tags=["Geofences"], responses=AUTH_ERRORS)
admin_only = Depends(require_roles(UserRole.ADMIN))


async def _list(db, zone_type: ZoneType | None, active_only: bool) -> list[Geofence]:
    stmt = select(Geofence).order_by(Geofence.name)
    if zone_type:
        stmt = stmt.where(Geofence.zone_type == zone_type)
    if active_only:
        stmt = stmt.where(Geofence.is_active.is_(True))
    return list((await db.scalars(stmt)).all())


@router.get("", response_model=list[GeofenceRead], summary="List geofences")
async def list_geofences(
    _: CurrentUser, db: DbSession, zone_type: ZoneType | None = None, active_only: bool = True
) -> list[Geofence]:
    return await _list(db, zone_type, active_only)


@router.get(
    "/geojson",
    summary="Geofences as a GeoJSON FeatureCollection",
    description="Drop-in layer for Leaflet / MapLibre: each feature's properties carry id, name and zone type.",
    response_model=dict[str, Any],
)
async def geofences_geojson(
    _: CurrentUser, db: DbSession, zone_type: ZoneType | None = None, active_only: bool = True
) -> dict[str, Any]:
    features = []
    for g in await _list(db, zone_type, active_only):
        read = GeofenceRead.model_validate(g)
        features.append(
            {
                "type": "Feature",
                "id": str(g.geofence_id),
                "geometry": read.boundary.model_dump(),
                "properties": {"geofence_id": str(g.geofence_id), "name": g.name, "zone_type": g.zone_type.value},
            }
        )
    return {"type": "FeatureCollection", "features": features}


@router.get(
    "/contains",
    response_model=GeofenceCheckResult,
    summary="Which geofences contain a point?",
    description="Handy for the driver app's test screen: shows which zone the phone is currently in.",
)
async def contains(
    _: CurrentUser,
    db: DbSession,
    redis: RedisClient,
    latitude: float = Query(..., ge=-90, le=90, description="WGS84 latitude"),
    longitude: float = Query(..., ge=-180, le=180, description="WGS84 longitude"),
) -> GeofenceCheckResult:
    inside = await GeofenceService(db, redis).containing(latitude, longitude)
    return GeofenceCheckResult(inside=[GeofenceRead.model_validate(g) for g in inside])


@router.post(
    "",
    response_model=GeofenceRead,
    status_code=201,
    summary="Create a geofence",
    dependencies=[admin_only],
    responses={409: {"description": "Name already used"}},
)
async def create_geofence(body: GeofenceCreate, db: DbSession) -> Geofence:
    g = Geofence(name=body.name, zone_type=body.zone_type, boundary=body.boundary.to_wkb(), is_active=body.is_active)
    db.add(g)
    await commit_or_conflict(db, "A geofence with this name already exists")
    await db.refresh(g)
    return g


@router.get("/{geofence_id}", response_model=GeofenceRead, summary="Get a geofence", responses=NOT_FOUND)
async def get_geofence(geofence_id: uuid.UUID, _: CurrentUser, db: DbSession) -> Geofence:
    g = await db.get(Geofence, geofence_id)
    if g is None:
        raise not_found("Geofence")
    return g


@router.patch(
    "/{geofence_id}", response_model=GeofenceRead, summary="Update a geofence", dependencies=[admin_only], responses=NOT_FOUND
)
async def update_geofence(geofence_id: uuid.UUID, body: GeofenceUpdate, db: DbSession) -> Geofence:
    g = await db.get(Geofence, geofence_id)
    if g is None:
        raise not_found("Geofence")
    data = body.model_dump(exclude_unset=True)
    if "boundary" in data:
        data["boundary"] = body.boundary.to_wkb() if body.boundary else g.boundary
    for k, v in data.items():
        setattr(g, k, v)
    await commit_or_conflict(db, "A geofence with this name already exists")
    await db.refresh(g)
    return g


@router.delete(
    "/{geofence_id}",
    status_code=204,
    summary="Delete a geofence",
    description="Past alerts keep their history (their geofence reference becomes null). Prefer `is_active=false`.",
    dependencies=[admin_only],
    responses=NOT_FOUND,
)
async def delete_geofence(geofence_id: uuid.UUID, db: DbSession) -> None:
    g = await db.get(Geofence, geofence_id)
    if g is None:
        raise not_found("Geofence")
    await db.delete(g)
    await db.commit()
