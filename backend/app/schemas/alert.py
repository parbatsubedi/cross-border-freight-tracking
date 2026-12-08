import uuid
from datetime import datetime
from typing import Any

from app.models.enums import AlertEventType
from app.schemas.common import ORMModel


class AlertEventRead(ORMModel):
    event_id: uuid.UUID
    shipment_id: uuid.UUID
    geofence_id: uuid.UUID | None
    event_type: AlertEventType
    details: dict[str, Any]
    occurred_at: datetime
    created_at: datetime
