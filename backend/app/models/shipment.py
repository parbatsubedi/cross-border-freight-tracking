import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from geoalchemy2 import Geometry, WKBElement
from sqlalchemy import Boolean, CheckConstraint, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint, false
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.enums import ShipmentStatus, db_enum
from app.models.mixins import TimestampMixin, uuid_pk

if TYPE_CHECKING:
    from app.models.company import Company
    from app.models.device import Device


class Shipment(TimestampMixin, Base):
    __tablename__ = "shipments"
    __table_args__ = (
        CheckConstraint(
            "temp_min_c IS NULL OR temp_max_c IS NULL OR temp_min_c < temp_max_c", name="cold_chain_temp_range"
        ),
    )

    shipment_id: Mapped[uuid.UUID] = uuid_pk()
    importer_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("companies.company_id", ondelete="RESTRICT"), nullable=False, index=True
    )
    clearing_agent_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("companies.company_id", ondelete="SET NULL"), index=True
    )
    tracking_code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    cargo_description: Mapped[str] = mapped_column(Text, nullable=False)
    # Nepal Customs import declaration (Pragyapan Patra) number; known only once lodged.
    pragyapan_patra_no: Mapped[str | None] = mapped_column(String(50), index=True)
    origin_name: Mapped[str] = mapped_column(String(200), nullable=False)
    destination_name: Mapped[str] = mapped_column(String(200), nullable=False)
    origin_location: Mapped[WKBElement | None] = mapped_column(
        Geometry(geometry_type="POINT", srid=4326, spatial_index=False)
    )
    destination_location: Mapped[WKBElement | None] = mapped_column(
        Geometry(geometry_type="POINT", srid=4326, spatial_index=False)
    )
    # Expected corridor (e.g. Pasang Lhamu Highway) used for route-deviation and along-route distance.
    planned_route: Mapped[WKBElement | None] = mapped_column(
        Geometry(geometry_type="LINESTRING", srid=4326, spatial_index=True)
    )
    status: Mapped[ShipmentStatus] = mapped_column(
        db_enum(ShipmentStatus, "shipment_status"),
        nullable=False,
        default=ShipmentStatus.CREATED,
        server_default=ShipmentStatus.CREATED.value,
        index=True,
    )
    predicted_eta: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    # Cold-chain monitoring (premium add-on): allowed ranges for container sensor readings.
    cold_chain_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=false())
    temp_min_c: Mapped[float | None] = mapped_column(Float)
    temp_max_c: Mapped[float | None] = mapped_column(Float)
    humidity_max_pct: Mapped[float | None] = mapped_column(Float)

    importer: Mapped["Company"] = relationship(foreign_keys=[importer_id], lazy="raise")
    clearing_agent: Mapped["Company | None"] = relationship(foreign_keys=[clearing_agent_id], lazy="raise")
    legs: Mapped[list["ShipmentLeg"]] = relationship(
        back_populates="shipment",
        order_by="ShipmentLeg.leg_sequence",
        cascade="all, delete-orphan",
        lazy="selectin",
    )


class ShipmentLeg(TimestampMixin, Base):
    """One vehicle hand-over segment, e.g. 1 = China -> border, 2 = border customs -> Kathmandu."""

    __tablename__ = "shipment_legs"
    __table_args__ = (
        UniqueConstraint("shipment_id", "leg_sequence"),
        CheckConstraint("leg_sequence >= 1", name="leg_sequence_positive"),
        CheckConstraint("ended_at IS NULL OR started_at IS NULL OR ended_at >= started_at", name="leg_time_order"),
    )

    leg_id: Mapped[uuid.UUID] = uuid_pk()
    shipment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("shipments.shipment_id", ondelete="CASCADE"), nullable=False, index=True
    )
    device_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("devices.device_id", ondelete="SET NULL"), index=True
    )
    leg_sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    vehicle_plate_no: Mapped[str | None] = mapped_column(String(30))
    driver_name: Mapped[str | None] = mapped_column(String(150))
    driver_phone: Mapped[str | None] = mapped_column(String(20))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    shipment: Mapped["Shipment"] = relationship(back_populates="legs", lazy="raise")
    device: Mapped["Device | None"] = relationship(lazy="raise")
