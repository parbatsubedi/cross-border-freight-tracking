import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Index, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.enums import AlertEventType, db_enum
from app.models.mixins import uuid_pk


class AlertEvent(Base):
    __tablename__ = "alert_events"
    __table_args__ = (Index("ix_alert_events_shipment_occurred", "shipment_id", "occurred_at"),)
    __mapper_args__ = {"eager_defaults": True}

    event_id: Mapped[uuid.UUID] = uuid_pk()
    shipment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("shipments.shipment_id", ondelete="CASCADE"), nullable=False
    )
    geofence_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("geofences.geofence_id", ondelete="SET NULL"), index=True
    )
    event_type: Mapped[AlertEventType] = mapped_column(
        db_enum(AlertEventType, "alert_event_type"), nullable=False, index=True
    )
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict, server_default="{}")
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
