"""PostGIS spatial geofencing, milestone events and remaining-distance computation.

Point-in-polygon
----------------
``ST_Within(point, boundary)`` is evaluated inside PostGIS. The GIST index on
``geofences.boundary`` first prunes candidates by bounding box (R-tree), then the
exact test runs the classic ray-casting (crossing-number) algorithm: a ray cast from
the point crosses the polygon boundary an odd number of times iff the point is inside.
``point_in_polygon`` below is a pure-Python reference implementation of the same
algorithm, used in unit tests and in the thesis evaluation.

Transitions
-----------
The set of geofences a shipment was inside at its previous fix is kept in Redis.
Set differences give *entered* and *exited* zones, which map to ``AlertEvent`` rows and
``Shipment.status`` changes:

==============  ======================  ===================  ======================
zone type       on enter                on exit              status change
==============  ======================  ===================  ======================
ORIGIN          ENTER_GEOFENCE          EXIT_GEOFENCE        CREATED -> IN_TRANSIT on exit
BORDER_PORT     ENTER_PORT              EXIT_GEOFENCE        -
CUSTOMS_YARD    ENTER_PORT              EXIT_CUSTOMS         -> AT_CUSTOMS / -> IN_TRANSIT
DESTINATION     ARRIVED_DESTINATION     EXIT_GEOFENCE        -> DELIVERED (terminal)
REST_AREA       ENTER_GEOFENCE          EXIT_GEOFENCE        -
==============  ======================  ===================  ======================

The Redis state is written after the events are flushed to the session; callers commit.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime

from redis.asyncio import Redis
from sqlalchemy import func, select, cast
from sqlalchemy.ext.asyncio import AsyncSession
from geoalchemy2 import Geography

from app.models import AlertEvent, AlertEventType, Geofence, Shipment, ShipmentStatus, ZoneType


def make_point(lat: float, lon: float):
    """SQL expression for a WGS84 point (note PostGIS order: lon, lat)."""
    return func.ST_SetSRID(func.ST_MakePoint(lon, lat), 4326)


def point_in_polygon(lat: float, lon: float, ring: Sequence[tuple[float, float]]) -> bool:
    """Ray-casting (even-odd) test. ``ring`` is a closed list of ``(lon, lat)`` vertices."""
    inside = False
    n = len(ring)
    j = n - 1
    for i in range(n):
        xi, yi = ring[i]
        xj, yj = ring[j]
        if (yi > lat) != (yj > lat):
            x_cross = (xj - xi) * (lat - yi) / (yj - yi) + xi
            if lon < x_cross:
                inside = not inside
        j = i
    return inside


_ENTER_EVENT = {
    ZoneType.ORIGIN: AlertEventType.ENTER_GEOFENCE,
    ZoneType.BORDER_PORT: AlertEventType.ENTER_PORT,
    ZoneType.CUSTOMS_YARD: AlertEventType.ENTER_PORT,
    ZoneType.DESTINATION: AlertEventType.ARRIVED_DESTINATION,
    ZoneType.REST_AREA: AlertEventType.ENTER_GEOFENCE,
}
_EXIT_EVENT = {
    ZoneType.CUSTOMS_YARD: AlertEventType.EXIT_CUSTOMS,
}


@dataclass
class GeofenceEvaluation:
    inside: list[Geofence]
    entered: list[Geofence] = field(default_factory=list)
    exited: list[Geofence] = field(default_factory=list)
    events: list[AlertEvent] = field(default_factory=list)
    new_status: ShipmentStatus | None = None

    @property
    def inside_ids(self) -> set[uuid.UUID]:
        return {g.geofence_id for g in self.inside}


@dataclass(frozen=True)
class RemainingDistance:
    great_circle_km: float | None
    along_route_km: float | None

    @property
    def best_km(self) -> float | None:
        return self.along_route_km if self.along_route_km is not None else self.great_circle_km


class GeofenceService:
    STATE_KEY = "geofence:state:{shipment_id}"
    STATE_TTL_SECONDS = 30 * 24 * 3600

    def __init__(self, session: AsyncSession, redis: Redis) -> None:
        self.session = session
        self.redis = redis

    async def containing(self, lat: float, lon: float) -> list[Geofence]:
        stmt = (
            select(Geofence)
            .where(Geofence.is_active.is_(True), func.ST_Within(make_point(lat, lon), Geofence.boundary))
            .order_by(Geofence.name)
        )
        return list((await self.session.scalars(stmt)).all())

    async def _previous_ids(self, shipment_id: uuid.UUID) -> set[uuid.UUID]:
        members = await self.redis.smembers(self.STATE_KEY.format(shipment_id=shipment_id))
        return {uuid.UUID(m) for m in members}

    async def _save_ids(self, shipment_id: uuid.UUID, ids: set[uuid.UUID]) -> None:
        key = self.STATE_KEY.format(shipment_id=shipment_id)
        pipe = self.redis.pipeline()
        pipe.delete(key)
        if ids:
            pipe.sadd(key, *(str(i) for i in ids))
            pipe.expire(key, self.STATE_TTL_SECONDS)
        await pipe.execute()

    async def evaluate(
        self,
        shipment: Shipment,
        lat: float,
        lon: float,
        occurred_at: datetime,
        device_id: uuid.UUID | None = None,
    ) -> GeofenceEvaluation:
        inside = await self.containing(lat, lon)
        current_ids = {g.geofence_id for g in inside}
        previous_ids = await self._previous_ids(shipment.shipment_id)

        entered = [g for g in inside if g.geofence_id not in previous_ids]
        exited_ids = previous_ids - current_ids
        exited: list[Geofence] = []
        if exited_ids:
            exited = list(
                (await self.session.scalars(select(Geofence).where(Geofence.geofence_id.in_(exited_ids)))).all()
            )

        result = GeofenceEvaluation(inside=inside, entered=entered, exited=exited)
        base_details = {"latitude": lat, "longitude": lon}
        if device_id:
            base_details["device_id"] = str(device_id)

        # Exits first, so "leave customs yard A and enter destination B" in one hop ends DELIVERED.
        for g in exited:
            event_type = _EXIT_EVENT.get(g.zone_type, AlertEventType.EXIT_GEOFENCE)
            result.events.append(self._event(shipment, g, event_type, occurred_at, base_details, "exit"))
            if g.zone_type == ZoneType.CUSTOMS_YARD and shipment.status == ShipmentStatus.AT_CUSTOMS:
                result.new_status = ShipmentStatus.IN_TRANSIT
            elif g.zone_type == ZoneType.ORIGIN and shipment.status == ShipmentStatus.CREATED:
                result.new_status = ShipmentStatus.IN_TRANSIT

        for g in entered:
            result.events.append(self._event(shipment, g, _ENTER_EVENT[g.zone_type], occurred_at, base_details, "enter"))
            if g.zone_type == ZoneType.CUSTOMS_YARD:
                result.new_status = ShipmentStatus.AT_CUSTOMS
            elif g.zone_type == ZoneType.DESTINATION:
                result.new_status = ShipmentStatus.DELIVERED

        if shipment.status == ShipmentStatus.DELIVERED:
            result.new_status = None  # terminal state
        if result.new_status is not None and result.new_status != shipment.status:
            for ev in result.events:
                ev.details = {**ev.details, "status_from": shipment.status.value, "status_to": result.new_status.value}
            shipment.status = result.new_status
            if result.new_status == ShipmentStatus.DELIVERED:
                for leg in await shipment.awaitable_attrs.legs:
                    if leg.started_at and leg.ended_at is None:
                        leg.ended_at = occurred_at
        else:
            result.new_status = None

        self.session.add_all(result.events)
        await self.session.flush()
        await self._save_ids(shipment.shipment_id, current_ids)
        return result

    @staticmethod
    def _event(
        shipment: Shipment, g: Geofence, event_type: AlertEventType, occurred_at: datetime, base: dict, transition: str
    ) -> AlertEvent:
        return AlertEvent(
            shipment_id=shipment.shipment_id,
            geofence_id=g.geofence_id,
            event_type=event_type,
            occurred_at=occurred_at,
            details={**base, "geofence_name": g.name, "zone_type": g.zone_type.value, "transition": transition},
        )

    async def remaining_distance(self, shipment: Shipment, lat: float, lon: float) -> RemainingDistance:
        """Great-circle (``ST_DistanceSphere``) and along-planned-route distance to the destination, in km."""
        pt = make_point(lat, lon)
        dest = func.coalesce(Shipment.destination_location, func.ST_EndPoint(Shipment.planned_route))
        route = Shipment.planned_route
        along = (
            # Remaining part of the corridor, measured on the spheroid ...
            func.ST_Length(cast(func.ST_LineSubstring(route, func.ST_LineLocatePoint(route, pt), 1.0), Geography))
            # ... plus the lateral offset of the vehicle from the corridor.
            + func.ST_DistanceSphere(pt, func.ST_ClosestPoint(route, pt))
        )
        stmt = select(func.ST_DistanceSphere(pt, dest), along).where(Shipment.shipment_id == shipment.shipment_id)
        row = (await self.session.execute(stmt)).one_or_none()
        if row is None:
            return RemainingDistance(None, None)
        gc, ar = row
        return RemainingDistance(
            great_circle_km=None if gc is None else gc / 1000.0,
            along_route_km=None if ar is None else ar / 1000.0,
        )

    async def distance_to_route_m(self, shipment: Shipment, lat: float, lon: float) -> float | None:
        stmt = select(
            func.ST_Distance(cast(Shipment.planned_route, Geography), cast(make_point(lat, lon), Geography))
        ).where(Shipment.shipment_id == shipment.shipment_id)
        return (await self.session.execute(stmt)).scalar_one_or_none()
