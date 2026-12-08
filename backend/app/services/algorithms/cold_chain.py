"""Cold-chain excursion monitoring (premium add-on).

Reefer containers of medicines, dairy or fresh produce must stay within a temperature band
(e.g. 2–8 °C for vaccines) and below a humidity ceiling. A reading outside the band opens an
*excursion* and raises one alert; the excursion closes only once readings return inside the
band by a hysteresis margin, so sensor noise around a limit does not spam alerts. Excursion
state per shipment lives in Redis; out-of-order (offline-synced) readings are ignored.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime

from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AlertEvent, AlertEventType, Shipment

TEMP_HYSTERESIS_C = 0.5
HUMIDITY_HYSTERESIS_PCT = 2.0


def temperature_state(value: float, lo: float | None, hi: float | None, in_excursion: bool) -> str | None:
    """Return ``"below"``/``"above"`` while in excursion, else ``None`` (with hysteresis on recovery)."""
    margin = TEMP_HYSTERESIS_C if in_excursion else 0.0
    if lo is not None and value < lo + margin:
        return "below"
    if hi is not None and value > hi - margin:
        return "above"
    return None


class ColdChainMonitor:
    STATE_KEY = "coldchain:state:{shipment_id}"
    STATE_TTL_SECONDS = 14 * 24 * 3600

    def __init__(self, session: AsyncSession, redis: Redis) -> None:
        self.session = session
        self.redis = redis

    async def evaluate(
        self,
        shipment: Shipment,
        temperature_c: float | None,
        humidity_pct: float | None,
        recorded_at: datetime,
        lat: float,
        lon: float,
        device_id: uuid.UUID | None = None,
    ) -> list[AlertEvent]:
        key = self.STATE_KEY.format(shipment_id=shipment.shipment_id)
        raw = await self.redis.get(key)
        state = json.loads(raw) if raw else {}
        t = recorded_at.timestamp()
        if state.get("last_t") and t <= state["last_t"]:
            return []
        state["last_t"] = t
        base = {"latitude": lat, "longitude": lon}
        if device_id:
            base["device_id"] = str(device_id)
        events: list[AlertEvent] = []

        if temperature_c is not None and (shipment.temp_min_c is not None or shipment.temp_max_c is not None):
            was = state.get("temp")
            now = temperature_state(temperature_c, shipment.temp_min_c, shipment.temp_max_c, bool(was))
            if now and not was:
                events.append(
                    AlertEvent(
                        shipment_id=shipment.shipment_id,
                        event_type=AlertEventType.TEMPERATURE_EXCURSION,
                        occurred_at=recorded_at,
                        details={**base, "temperature_c": temperature_c, "direction": now,
                                 "temp_min_c": shipment.temp_min_c, "temp_max_c": shipment.temp_max_c},
                    )
                )
            state["temp"] = now

        if humidity_pct is not None and shipment.humidity_max_pct is not None:
            was = bool(state.get("hum"))
            limit = shipment.humidity_max_pct - (HUMIDITY_HYSTERESIS_PCT if was else 0.0)
            now = humidity_pct > limit
            if now and not was:
                events.append(
                    AlertEvent(
                        shipment_id=shipment.shipment_id,
                        event_type=AlertEventType.HUMIDITY_EXCURSION,
                        occurred_at=recorded_at,
                        details={**base, "humidity_pct": humidity_pct, "humidity_max_pct": shipment.humidity_max_pct},
                    )
                )
            state["hum"] = now

        if events:
            self.session.add_all(events)
            await self.session.flush()
        await self.redis.set(key, json.dumps(state), ex=self.STATE_TTL_SECONDS)
        return events
