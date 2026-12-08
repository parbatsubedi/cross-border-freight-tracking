"""Domain enumerations.

Stored as VARCHAR + CHECK constraint (``native_enum=False``) rather than native
PostgreSQL ENUM types, so new values can be added with a plain migration instead
of ``ALTER TYPE ... ADD VALUE`` (which cannot run inside a transaction).
"""

import enum

from sqlalchemy import Enum as SAEnum


class CompanyType(str, enum.Enum):
    IMPORTER = "IMPORTER"
    EXPORTER = "EXPORTER"
    FORWARDER = "FORWARDER"
    CLEARING_AGENT = "CLEARING_AGENT"


class UserRole(str, enum.Enum):
    ADMIN = "ADMIN"
    SME_OWNER = "SME_OWNER"
    AGENT = "AGENT"
    DRIVER = "DRIVER"


class Language(str, enum.Enum):
    EN = "en"
    NE = "ne"
    ZH = "zh"


class DeviceType(str, enum.Enum):
    IOT_TRACKER = "IOT_TRACKER"
    MOBILE_APP = "MOBILE_APP"


class ShipmentStatus(str, enum.Enum):
    CREATED = "CREATED"
    IN_TRANSIT = "IN_TRANSIT"
    AT_CUSTOMS = "AT_CUSTOMS"
    DELIVERED = "DELIVERED"


class ZoneType(str, enum.Enum):
    ORIGIN = "ORIGIN"
    BORDER_PORT = "BORDER_PORT"
    CUSTOMS_YARD = "CUSTOMS_YARD"
    DESTINATION = "DESTINATION"
    # Sanctioned overnight/rest stops: long stops here are not anomalies.
    REST_AREA = "REST_AREA"


class AlertEventType(str, enum.Enum):
    ENTER_PORT = "ENTER_PORT"
    EXIT_CUSTOMS = "EXIT_CUSTOMS"
    LONG_STOP_ANOMALY = "LONG_STOP_ANOMALY"
    ROUTE_DEVIATION = "ROUTE_DEVIATION"
    TAMPER_ALERT = "TAMPER_ALERT"
    # Generic transitions for zones without a dedicated milestone (origin, rest areas).
    ENTER_GEOFENCE = "ENTER_GEOFENCE"
    EXIT_GEOFENCE = "EXIT_GEOFENCE"
    ARRIVED_DESTINATION = "ARRIVED_DESTINATION"
    # Cold-chain premium add-on (reefer containers: medicines, dairy, fresh produce).
    TEMPERATURE_EXCURSION = "TEMPERATURE_EXCURSION"
    HUMIDITY_EXCURSION = "HUMIDITY_EXCURSION"


def db_enum(enum_cls: type[enum.Enum], name: str) -> SAEnum:
    """VARCHAR-backed enum persisting the member *values* (e.g. ``"en"``), with a CHECK constraint."""
    return SAEnum(
        enum_cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=32,
        validate_strings=True,
        values_callable=lambda e: [m.value for m in e],
    )
