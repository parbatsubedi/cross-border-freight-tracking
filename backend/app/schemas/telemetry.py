import uuid
from datetime import datetime, timedelta, timezone

from pydantic import BaseModel, Field, field_validator

from app.models.enums import ShipmentStatus
from app.schemas.alert import AlertEventRead
from app.schemas.geo import Latitude, Longitude


class TelemetryIn(BaseModel):
    """One GPS fix from a clip-on IoT tracker or the driver mobile web app."""

    device_identifier: str = Field(min_length=3, max_length=64, examples=["TEST-PHONE-01"])
    latitude: Latitude = Field(examples=[27.6710])
    longitude: Longitude = Field(examples=[85.4298])
    recorded_at: datetime = Field(description="Device time of the fix (ISO-8601 with timezone).")
    speed_kmh: float | None = Field(default=None, ge=0, le=200)
    altitude_m: float | None = Field(default=None, ge=-500, le=9000)
    accuracy_m: float | None = Field(default=None, gt=0, le=5000, description="Reported horizontal accuracy (1-sigma).")
    battery_level: int | None = Field(default=None, ge=0, le=100)
    door_open: bool | None = Field(
        default=None, description="Container ambient-light sensor: true when the door is open (tamper detection)."
    )
    temperature_c: float | None = Field(default=None, ge=-50, le=80, description="Cold-chain container temperature.")
    humidity_pct: float | None = Field(default=None, ge=0, le=100, description="Cold-chain relative humidity.")
    is_offline_sync: bool = False

    @field_validator("recorded_at")
    @classmethod
    def _aware_and_not_future(cls, v: datetime) -> datetime:
        if v.tzinfo is None:
            v = v.replace(tzinfo=timezone.utc)
        if v > datetime.now(timezone.utc) + timedelta(minutes=5):
            raise ValueError("recorded_at is in the future")
        return v


class TelemetryBatchIn(BaseModel):
    """Points buffered on the device while out of coverage (e.g. Trishuli gorge); processed in time order."""

    points: list[TelemetryIn] = Field(min_length=1, max_length=1000)


class TelemetryResult(BaseModel):
    log_id: int
    device_id: uuid.UUID
    shipment_id: uuid.UUID | None
    filtered_latitude: float
    filtered_longitude: float
    estimated_speed_kmh: float
    gps_outlier_rejected: bool
    map_matched: bool
    shipment_status: ShipmentStatus | None
    remaining_distance_km: float | None
    predicted_eta: datetime | None
    alerts: list[AlertEventRead]


class TelemetryBatchResult(BaseModel):
    processed: int
    results: list[TelemetryResult]
