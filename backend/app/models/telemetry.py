import uuid
from datetime import datetime

from geoalchemy2 import Geometry, WKBElement
from sqlalchemy import BigInteger, Boolean, DateTime, Float, ForeignKey, Identity, Index, SmallInteger, false, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class TelemetryLog(Base):
    """Append-only GPS telemetry. ``raw_location`` is the device fix; ``filtered_location`` is EKF + map-matched."""

    __tablename__ = "telemetry_logs"
    __table_args__ = (Index("ix_telemetry_logs_device_recorded", "device_id", "recorded_at"),)
    __mapper_args__ = {"eager_defaults": True}

    log_id: Mapped[int] = mapped_column(BigInteger, Identity(always=False), primary_key=True)
    device_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("devices.device_id", ondelete="CASCADE"), nullable=False
    )
    raw_location: Mapped[WKBElement] = mapped_column(
        Geometry(geometry_type="POINT", srid=4326, spatial_index=False), nullable=False
    )
    filtered_location: Mapped[WKBElement | None] = mapped_column(
        Geometry(geometry_type="POINT", srid=4326, spatial_index=True)
    )
    speed_kmh: Mapped[float | None] = mapped_column(Float)
    altitude_m: Mapped[float | None] = mapped_column(Float)
    battery_level: Mapped[int | None] = mapped_column(SmallInteger)
    # Cold-chain sensor readings (optional; reefer trackers only).
    temperature_c: Mapped[float | None] = mapped_column(Float)
    humidity_pct: Mapped[float | None] = mapped_column(Float)
    # True when buffered on the device while out of coverage and uploaded later.
    is_offline_sync: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=false())
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
