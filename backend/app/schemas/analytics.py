import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.models.enums import AlertEventType, ShipmentStatus


class SummaryResponse(BaseModel):
    shipments_by_status: dict[ShipmentStatus, int]
    active_shipments: int = Field(description="CREATED + IN_TRANSIT + AT_CUSTOMS")
    cold_chain_shipments: int
    alerts_last_24h: dict[AlertEventType, int]
    devices_reporting_last_hour: int


class StopHotspot(BaseModel):
    latitude: float
    longitude: float
    radius_m: float
    n_points: int
    n_shipments: int
    total_dwell_minutes: float
    first_seen: datetime
    last_seen: datetime
    geofence_name: str | None = Field(description="Geofence containing the hotspot centre, if any (sanctioned stop).")
    sanctioned: bool


class StopHotspotsResponse(BaseModel):
    eps_m: float
    min_samples: int
    points_analysed: int
    hotspots: list[StopHotspot]


class CustomsDwell(BaseModel):
    geofence_id: uuid.UUID
    geofence_name: str
    completed_visits: int
    in_progress: int
    mean_hours: float | None
    median_hours: float | None
    p90_hours: float | None
    max_hours: float | None
    durations_hours: list[float]
