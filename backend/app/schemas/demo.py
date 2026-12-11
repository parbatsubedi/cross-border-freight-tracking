import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.models.enums import ShipmentStatus


class ScenarioIn(BaseModel):
    """What the simulated truck does on its way. Every event is optional."""

    customs_hold_hours: float = Field(3.0, ge=0, le=12, description="Simulated hours parked in the first customs yard on the route.")
    landslide_hours: float = Field(
        0.0, ge=0, le=8, description="Unscheduled stop at 45 % of the route (e.g. landslide). Above 2 h it raises LONG_STOP_ANOMALY."
    )
    route_deviation: bool = Field(True, description="~1.5 km detour at 60 % of the route (ROUTE_DEVIATION).")
    door_tamper: bool = Field(True, description="Container door opens at 70 % of the route (TAMPER_ALERT).")
    temperature_excursion: bool = Field(True, description="Cold-chain shipments only: reefer warms above range at 25-30 %.")
    gps_spikes: bool = Field(True, description="Add multipath GPS spikes (2 % of fixes) for the EKF to reject.")
    speed_kmh: float = Field(35.0, ge=10, le=80, description="Average simulated driving speed.")
    seed: int = Field(1, ge=0, le=10_000, description="Random seed; the same seed replays the same trip.")


class SimulationStart(ScenarioIn):
    shipment_id: uuid.UUID
    duration_minutes: float = Field(5.0, ge=1, le=60, description="Real minutes the whole trip should take on screen.")
    interval_seconds: float = Field(2.0, ge=0.5, le=10, description="Real seconds between two fixes.")


class HistoryTripStart(ScenarioIn):
    template_shipment_id: uuid.UUID = Field(description="Shipment whose route, companies and cold-chain settings are copied.")
    customs_hold_hours: float = Field(4.0, ge=0, le=12)
    landslide_hours: float = Field(2.5, ge=0, le=8)


class SimulationStatus(BaseModel):
    shipment_id: uuid.UUID
    tracking_code: str
    device_identifier: str
    mode: Literal["live", "history"] = Field(description="`live`: replayed in real time; `history`: a past trip, sent at once.")
    state: Literal["running", "finished", "stopped", "failed"]
    fixes_sent: int
    fixes_total: int
    progress_pct: float
    speedup: float = Field(description="Simulated seconds per real second (live mode).")
    simulated_hours: float = Field(description="Length of the simulated trip in simulated hours.")
    started_at: datetime
    ends_at: datetime | None = Field(description="When a live run is expected to finish.")
    finished_at: datetime | None
    shipment_status: ShipmentStatus | None
    remaining_distance_km: float | None
    alerts: dict[str, int] = Field(description="Alerts raised so far, by event type.")
    error: str | None
