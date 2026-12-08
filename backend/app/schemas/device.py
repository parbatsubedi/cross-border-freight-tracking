import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.models.enums import DeviceType
from app.schemas.common import ORMModel


class DeviceCreate(BaseModel):
    device_identifier: str = Field(
        min_length=3,
        max_length=64,
        pattern=r"^[A-Za-z0-9._:-]+$",
        description="15-digit IMEI for IoT trackers or the app install ID for driver phones.",
        examples=["TEST-PHONE-01"],
    )
    device_type: DeviceType
    is_active: bool = True
    company_id: uuid.UUID | None = Field(
        default=None, description="Owner company. Ignored for non-admins (always their own company)."
    )


class DeviceUpdate(BaseModel):
    is_active: bool | None = None
    device_type: DeviceType | None = None
    company_id: uuid.UUID | None = Field(default=None, description="Admins only: transfer ownership.")


class DeviceRead(ORMModel):
    device_id: uuid.UUID
    device_identifier: str
    device_type: DeviceType
    company_id: uuid.UUID | None
    is_active: bool
    last_seen_at: datetime | None
    created_at: datetime
