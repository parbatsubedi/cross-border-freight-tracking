import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.models.enums import ZoneType
from app.schemas.common import ORMModel
from app.schemas.geo import GeoJSONPolygon, PolygonOut


class GeofenceCreate(BaseModel):
    name: str = Field(min_length=2, max_length=150, examples=["Bhaktapur Test Zone"])
    zone_type: ZoneType
    boundary: GeoJSONPolygon
    is_active: bool = True


class GeofenceUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=150)
    zone_type: ZoneType | None = None
    boundary: GeoJSONPolygon | None = None
    is_active: bool | None = None


class GeofenceRead(ORMModel):
    geofence_id: uuid.UUID
    name: str
    zone_type: ZoneType
    boundary: PolygonOut
    is_active: bool
    created_at: datetime


class GeofenceCheckResult(BaseModel):
    inside: list[GeofenceRead]
