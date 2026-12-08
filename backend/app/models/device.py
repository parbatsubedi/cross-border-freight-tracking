import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, String, true
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.enums import DeviceType, db_enum
from app.models.mixins import TimestampMixin, uuid_pk


class Device(TimestampMixin, Base):
    __tablename__ = "devices"

    device_id: Mapped[uuid.UUID] = uuid_pk()
    # IMEI for clip-on IoT trackers, or an app-generated install ID for driver phones.
    device_identifier: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    # Owning company (importer, forwarder ...). NULL = platform pool, assignable by admins only.
    company_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("companies.company_id", ondelete="SET NULL"), index=True
    )
    device_type: Mapped[DeviceType] = mapped_column(db_enum(DeviceType, "device_type"), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=true())
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
