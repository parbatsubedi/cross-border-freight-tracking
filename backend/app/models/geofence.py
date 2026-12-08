import uuid

from geoalchemy2 import Geometry, WKBElement
from sqlalchemy import Boolean, String, true
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.enums import ZoneType, db_enum
from app.models.mixins import TimestampMixin, uuid_pk


class Geofence(TimestampMixin, Base):
    __tablename__ = "geofences"

    geofence_id: Mapped[uuid.UUID] = uuid_pk()
    name: Mapped[str] = mapped_column(String(150), unique=True, nullable=False)
    zone_type: Mapped[ZoneType] = mapped_column(db_enum(ZoneType, "zone_type"), nullable=False, index=True)
    boundary: Mapped[WKBElement] = mapped_column(
        Geometry(geometry_type="POLYGON", srid=4326, spatial_index=True), nullable=False
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=true())
