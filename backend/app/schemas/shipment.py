import uuid
from datetime import datetime

from pydantic import BaseModel, Field, model_validator

from app.models.enums import ShipmentStatus
from app.schemas.common import ORMModel, PhoneNumber
from app.schemas.geo import GeoJSONLineString, GeoPoint, LineStringOut, PointOut

TRACKING_CODE_PATTERN = r"^[A-Z]{2,4}-[A-Z]{2}-[A-Z0-9]{3,12}$"


class ShipmentLegBase(BaseModel):
    leg_sequence: int = Field(ge=1, description="1 = China -> border, 2 = border customs -> Kathmandu.")
    device_id: uuid.UUID | None = None
    vehicle_plate_no: str | None = Field(default=None, max_length=30, examples=["BA 2 KHA 4521"])
    driver_name: str | None = Field(default=None, max_length=150, examples=["Ram Bahadur Tamang"])
    driver_phone: PhoneNumber | None = None
    started_at: datetime | None = None
    ended_at: datetime | None = None

    @model_validator(mode="after")
    def _time_order(self):
        if self.started_at and self.ended_at and self.ended_at < self.started_at:
            raise ValueError("ended_at must be after started_at")
        return self


class ShipmentLegCreate(ShipmentLegBase):
    pass


class ShipmentLegUpdate(BaseModel):
    device_id: uuid.UUID | None = None
    vehicle_plate_no: str | None = Field(default=None, max_length=30)
    driver_name: str | None = Field(default=None, max_length=150)
    driver_phone: PhoneNumber | None = None
    started_at: datetime | None = None
    ended_at: datetime | None = None


class ShipmentLegRead(ORMModel, ShipmentLegBase):
    leg_id: uuid.UUID
    shipment_id: uuid.UUID
    driver_phone: str | None = None


class ColdChainFields(BaseModel):
    cold_chain_enabled: bool = Field(default=False, description="Premium add-on: monitor container temperature/humidity.")
    temp_min_c: float | None = Field(default=None, ge=-40, le=60, examples=[2.0])
    temp_max_c: float | None = Field(default=None, ge=-40, le=60, examples=[8.0])
    humidity_max_pct: float | None = Field(default=None, gt=0, le=100, examples=[75.0])

    @model_validator(mode="after")
    def _cold_chain_limits(self):
        if self.temp_min_c is not None and self.temp_max_c is not None and self.temp_min_c >= self.temp_max_c:
            raise ValueError("temp_min_c must be lower than temp_max_c")
        if self.cold_chain_enabled and self.temp_min_c is None and self.temp_max_c is None and self.humidity_max_pct is None:
            raise ValueError("cold chain needs at least one limit (temp_min_c, temp_max_c or humidity_max_pct)")
        return self


class ShipmentCreate(ColdChainFields):
    importer_id: uuid.UUID
    clearing_agent_id: uuid.UUID | None = None
    tracking_code: str = Field(pattern=TRACKING_CODE_PATTERN, examples=["NPL-CN-8842"])
    cargo_description: str = Field(min_length=3, examples=["1x40ft container - solar inverters"])
    pragyapan_patra_no: str | None = Field(default=None, max_length=50, examples=["PP-2083-RSG-004521"])
    origin_name: str = Field(min_length=2, max_length=200, examples=["Gyirong (Kerung) Port, Tibet, China"])
    destination_name: str = Field(min_length=2, max_length=200, examples=["Chobhar Dry Port, Kathmandu"])
    origin_location: GeoPoint | None = None
    destination_location: GeoPoint | None = None
    planned_route: GeoJSONLineString | None = None
    legs: list[ShipmentLegCreate] = Field(default_factory=list)

    @model_validator(mode="after")
    def _unique_legs(self):
        seqs = [leg.leg_sequence for leg in self.legs]
        if len(seqs) != len(set(seqs)):
            raise ValueError("leg_sequence values must be unique")
        return self


class ShipmentUpdate(BaseModel):
    clearing_agent_id: uuid.UUID | None = None
    cargo_description: str | None = Field(default=None, min_length=3)
    pragyapan_patra_no: str | None = Field(default=None, max_length=50)
    destination_name: str | None = Field(default=None, min_length=2, max_length=200)
    destination_location: GeoPoint | None = None
    planned_route: GeoJSONLineString | None = None
    status: ShipmentStatus | None = None
    cold_chain_enabled: bool | None = None
    temp_min_c: float | None = Field(default=None, ge=-40, le=60)
    temp_max_c: float | None = Field(default=None, ge=-40, le=60)
    humidity_max_pct: float | None = Field(default=None, gt=0, le=100)


class ShipmentRead(ORMModel):
    shipment_id: uuid.UUID
    importer_id: uuid.UUID
    clearing_agent_id: uuid.UUID | None
    tracking_code: str
    cargo_description: str
    pragyapan_patra_no: str | None
    origin_name: str
    destination_name: str
    origin_location: PointOut | None
    destination_location: PointOut | None
    status: ShipmentStatus
    predicted_eta: datetime | None
    cold_chain_enabled: bool
    temp_min_c: float | None
    temp_max_c: float | None
    humidity_max_pct: float | None
    created_at: datetime
    updated_at: datetime
    legs: list[ShipmentLegRead]


class ShipmentDetail(ShipmentRead):
    planned_route: LineStringOut | None


class LivePosition(BaseModel):
    latitude: float
    longitude: float
    speed_kmh: float | None
    altitude_m: float | None
    temperature_c: float | None = None
    humidity_pct: float | None = None
    battery_level: int | None = None
    recorded_at: datetime
    device_id: uuid.UUID


class ShipmentTracking(BaseModel):
    """Everything a live tracking screen needs in one call."""

    shipment: ShipmentRead
    current_position: LivePosition | None
    active_leg_sequence: int | None
    remaining_distance_km: float | None = Field(description="Along the planned route when known, else great-circle.")
    predicted_eta: datetime | None
    eta_minutes: float | None


class TrackPoint(BaseModel):
    latitude: float
    longitude: float
    raw_latitude: float
    raw_longitude: float
    speed_kmh: float | None
    altitude_m: float | None
    battery_level: int | None
    temperature_c: float | None = None
    humidity_pct: float | None = None
    is_offline_sync: bool
    recorded_at: datetime


class EtaResponse(BaseModel):
    shipment_id: uuid.UUID
    eta_minutes: float
    predicted_eta: datetime
    remaining_distance_km: float
    features: dict[str, float]


class DriverAssignment(BaseModel):
    """An active leg the logged-in driver is driving, with the device the app must report as."""

    shipment: ShipmentRead
    leg: ShipmentLegRead
    device_identifier: str | None
