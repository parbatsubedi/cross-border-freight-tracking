import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select

from app.api.deps import AUTH_ERRORS, NOT_FOUND, DbSession, commit_or_conflict, not_found, require_roles
from app.models import Device, DeviceType, UserRole
from app.schemas.common import Page
from app.schemas.device import DeviceCreate, DeviceRead, DeviceUpdate

router = APIRouter(
    prefix="/devices",
    tags=["Devices"],
    responses=AUTH_ERRORS,
    dependencies=[Depends(require_roles(UserRole.ADMIN, UserRole.SME_OWNER, UserRole.AGENT))],
)


@router.get("", response_model=Page[DeviceRead], summary="List tracking devices")
async def list_devices(
    db: DbSession,
    device_type: DeviceType | None = None,
    is_active: bool | None = None,
    q: str | None = Query(None, description="Search by IMEI / app ID"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> Page[DeviceRead]:
    stmt = select(Device)
    if device_type:
        stmt = stmt.where(Device.device_type == device_type)
    if is_active is not None:
        stmt = stmt.where(Device.is_active.is_(is_active))
    if q:
        stmt = stmt.where(Device.device_identifier.ilike(f"%{q}%"))
    total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = (await db.scalars(stmt.order_by(Device.device_identifier).limit(limit).offset(offset))).all()
    return Page(items=[DeviceRead.model_validate(r) for r in rows], total=total or 0, limit=limit, offset=offset)


@router.post(
    "",
    response_model=DeviceRead,
    status_code=201,
    summary="Register a device",
    description="Register a clip-on IoT tracker (IMEI) or a driver phone (app install ID) before assigning it to a leg.",
    responses={409: {"description": "Device identifier already registered"}},
)
async def create_device(body: DeviceCreate, db: DbSession) -> Device:
    device = Device(**body.model_dump())
    db.add(device)
    await commit_or_conflict(db, "A device with this identifier already exists")
    return device


@router.get("/{device_id}", response_model=DeviceRead, summary="Get a device", responses=NOT_FOUND)
async def get_device(device_id: uuid.UUID, db: DbSession) -> Device:
    device = await db.get(Device, device_id)
    if device is None:
        raise not_found("Device")
    return device


@router.patch(
    "/{device_id}", response_model=DeviceRead, summary="Update / deactivate a device", responses=NOT_FOUND
)
async def update_device(device_id: uuid.UUID, body: DeviceUpdate, db: DbSession) -> Device:
    device = await db.get(Device, device_id)
    if device is None:
        raise not_found("Device")
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(device, k, v)
    await db.commit()
    return device
