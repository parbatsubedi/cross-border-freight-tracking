"""ORM models. Every model is imported here so Alembic autogenerate sees the full metadata."""

from app.core.database import Base
from app.models.alert import AlertEvent
from app.models.company import Company
from app.models.device import Device
from app.models.enums import (
    AlertEventType,
    CompanyType,
    DeviceType,
    Language,
    ShipmentStatus,
    UserRole,
    ZoneType,
)
from app.models.geofence import Geofence
from app.models.shipment import Shipment, ShipmentLeg
from app.models.telemetry import TelemetryLog
from app.models.user import User

__all__ = [
    "AlertEvent",
    "AlertEventType",
    "Base",
    "Company",
    "CompanyType",
    "Device",
    "DeviceType",
    "Geofence",
    "Language",
    "Shipment",
    "ShipmentLeg",
    "ShipmentStatus",
    "TelemetryLog",
    "User",
    "UserRole",
    "ZoneType",
]
