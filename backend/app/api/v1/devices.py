import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select

from app.api.deps import AUTH_ERRORS, NOT_FOUND, CurrentUser, DbSession, commit_or_conflict, not_found, require_roles
from app.models import Company, Device, DeviceType, User, UserRole
from app.schemas.common import Page
from app.schemas.device import DeviceCreate, DeviceRead, DeviceUpdate

router = APIRouter(
    prefix="/devices",
    tags=["Devices"],
    responses=AUTH_ERRORS,
    dependencies=[Depends(require_roles(UserRole.ADMIN, UserRole.SME_OWNER, UserRole.AGENT))],
)


def _scoped(user: User):
    stmt = select(Device)
    if user.role != UserRole.ADMIN:
        stmt = stmt.where(Device.company_id == user.company_id)
    return stmt


async def _get_or_404(db, user: User, device_id: uuid.UUID) -> Device:
    device = (await db.scalars(_scoped(user).where(Device.device_id == device_id))).one_or_none()
    if device is None:
        raise not_found("Device")
    return device


@router.get(
    "",
    response_model=Page[DeviceRead],
    summary="List tracking devices",
    description="Admins see every device; company users see devices owned by their company.",
)
async def list_devices(
    user: CurrentUser,
    db: DbSession,
    device_type: DeviceType | None = None,
    is_active: bool | None = None,
    q: str | None = Query(None, description="Search by IMEI / app ID"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> Page[DeviceRead]:
    stmt = _scoped(user)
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
    description="Register a clip-on IoT tracker (IMEI) or a driver phone (app install ID) before assigning it to "
    "a leg. Non-admin devices are always owned by the caller's company.",
    responses={409: {"description": "Device identifier already registered"}, 422: {"description": "Unknown company"}},
)
async def create_device(body: DeviceCreate, user: CurrentUser, db: DbSession) -> Device:
    data = body.model_dump()
    if user.role != UserRole.ADMIN:
        data["company_id"] = user.company_id
    elif data["company_id"] and await db.get(Company, data["company_id"]) is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "company_id does not exist")
    device = Device(**data)
    db.add(device)
    await commit_or_conflict(db, "A device with this identifier already exists")
    return device


@router.get("/{device_id}", response_model=DeviceRead, summary="Get a device", responses=NOT_FOUND)
async def get_device(device_id: uuid.UUID, user: CurrentUser, db: DbSession) -> Device:
    return await _get_or_404(db, user, device_id)


@router.patch(
    "/{device_id}",
    response_model=DeviceRead,
    summary="Update / deactivate a device",
    description="Deactivated devices are rejected at telemetry ingestion. Only admins may change ownership.",
    responses=NOT_FOUND,
)
async def update_device(device_id: uuid.UUID, body: DeviceUpdate, user: CurrentUser, db: DbSession) -> Device:
    device = await _get_or_404(db, user, device_id)
    data = body.model_dump(exclude_unset=True)
    if "company_id" in data and user.role != UserRole.ADMIN:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only admins can transfer device ownership")
    for k, v in data.items():
        setattr(device, k, v)
    await commit_or_conflict(db, "Company does not exist")
    return device
