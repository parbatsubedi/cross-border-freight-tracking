"""Shipment queries shared by the API and the tracking pipeline, including row-level access scope."""

import uuid
from datetime import datetime

from geoalchemy2.shape import to_shape
from sqlalchemy import Select, exists, false, or_, select, true
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AlertEvent, AlertEventType, Shipment, ShipmentLeg, ShipmentStatus, TelemetryLog, User, UserRole


def scope_clause(user: User):
    """Which shipments a user may see: admins all; company users their own; drivers those they drive."""
    if user.role == UserRole.ADMIN:
        return true()
    if user.role == UserRole.DRIVER:
        return exists().where(ShipmentLeg.shipment_id == Shipment.shipment_id, ShipmentLeg.driver_phone == user.phone_number)
    if user.company_id is None:
        return false()
    return or_(Shipment.importer_id == user.company_id, Shipment.clearing_agent_id == user.company_id)


def scoped_select(user: User) -> Select[tuple[Shipment]]:
    return select(Shipment).where(scope_clause(user))


async def get_scoped(session: AsyncSession, user: User, shipment_id: uuid.UUID) -> Shipment | None:
    return (await session.scalars(scoped_select(user).where(Shipment.shipment_id == shipment_id))).one_or_none()


async def active_shipment_for_device(
    session: AsyncSession, device_id: uuid.UUID, at: datetime
) -> tuple[Shipment, ShipmentLeg] | None:
    """The shipment leg this device is assigned to at time ``at`` (handles offline-synced old fixes)."""
    stmt = (
        select(ShipmentLeg, Shipment)
        .join(Shipment, Shipment.shipment_id == ShipmentLeg.shipment_id)
        .where(
            ShipmentLeg.device_id == device_id,
            ShipmentLeg.started_at.is_not(None),
            ShipmentLeg.started_at <= at,
            or_(ShipmentLeg.ended_at.is_(None), ShipmentLeg.ended_at >= at),
        )
        .order_by(ShipmentLeg.started_at.desc())
        .limit(1)
    )
    row = (await session.execute(stmt)).first()
    return (row[1], row[0]) if row else None


async def customs_clearance_pending(session: AsyncSession, shipment: Shipment) -> bool:
    """Customs still ahead or ongoing: no EXIT_CUSTOMS milestone recorded yet (or currently in a yard)."""
    if shipment.status == ShipmentStatus.AT_CUSTOMS:
        return True
    if shipment.status == ShipmentStatus.DELIVERED:
        return False
    cleared = await session.scalar(
        select(
            exists().where(
                AlertEvent.shipment_id == shipment.shipment_id, AlertEvent.event_type == AlertEventType.EXIT_CUSTOMS
            )
        )
    )
    return not cleared


async def latest_position(session: AsyncSession, shipment: Shipment) -> TelemetryLog | None:
    """Most recent fix from any device assigned to the shipment, within that device's leg window."""
    stmt = (
        select(TelemetryLog)
        .join(ShipmentLeg, ShipmentLeg.device_id == TelemetryLog.device_id)
        .where(
            ShipmentLeg.shipment_id == shipment.shipment_id,
            ShipmentLeg.started_at.is_not(None),
            TelemetryLog.recorded_at >= ShipmentLeg.started_at,
            or_(ShipmentLeg.ended_at.is_(None), TelemetryLog.recorded_at <= ShipmentLeg.ended_at),
        )
        .order_by(TelemetryLog.recorded_at.desc())
        .limit(1)
    )
    return (await session.scalars(stmt)).first()


async def track_history(
    session: AsyncSession, shipment: Shipment, since: datetime | None, limit: int
) -> list[TelemetryLog]:
    stmt = (
        select(TelemetryLog)
        .join(ShipmentLeg, ShipmentLeg.device_id == TelemetryLog.device_id)
        .where(
            ShipmentLeg.shipment_id == shipment.shipment_id,
            ShipmentLeg.started_at.is_not(None),
            TelemetryLog.recorded_at >= ShipmentLeg.started_at,
            or_(ShipmentLeg.ended_at.is_(None), TelemetryLog.recorded_at <= ShipmentLeg.ended_at),
        )
        .order_by(TelemetryLog.recorded_at.desc())
        .limit(limit)
    )
    if since is not None:
        stmt = stmt.where(TelemetryLog.recorded_at >= since)
    return list(reversed((await session.scalars(stmt)).all()))


def point_latlon(geom) -> tuple[float, float]:
    shp = to_shape(geom)
    return shp.y, shp.x
