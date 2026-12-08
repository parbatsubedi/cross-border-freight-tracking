from fastapi import APIRouter, Depends
from sqlalchemy import select

from app.api.deps import AUTH_ERRORS, CurrentUser, DbSession, require_roles
from app.models import Device, Shipment, ShipmentLeg, ShipmentStatus, UserRole
from app.schemas.shipment import DriverAssignment, ShipmentLegRead, ShipmentRead

router = APIRouter(
    prefix="/driver",
    tags=["Driver app"],
    responses=AUTH_ERRORS,
    dependencies=[Depends(require_roles(UserRole.DRIVER))],
)


@router.get(
    "/assignments",
    response_model=list[DriverAssignment],
    summary="My current assignments",
    description="Open legs (not ended, shipment not delivered) where the logged-in driver is the driver, matched by "
    "phone number. The driver app uses `device_identifier` when posting telemetry, so the driver never types it.",
)
async def my_assignments(user: CurrentUser, db: DbSession) -> list[DriverAssignment]:
    stmt = (
        select(ShipmentLeg, Shipment, Device.device_identifier)
        .join(Shipment, Shipment.shipment_id == ShipmentLeg.shipment_id)
        .outerjoin(Device, Device.device_id == ShipmentLeg.device_id)
        .where(
            ShipmentLeg.driver_phone == user.phone_number,
            ShipmentLeg.ended_at.is_(None),
            Shipment.status != ShipmentStatus.DELIVERED,
        )
        .order_by(ShipmentLeg.started_at.desc().nulls_last())
    )
    return [
        DriverAssignment(
            shipment=ShipmentRead.model_validate(shipment), leg=ShipmentLegRead.model_validate(leg),
            device_identifier=identifier,
        )
        for leg, shipment, identifier in (await db.execute(stmt)).all()
    ]
