from datetime import datetime, timedelta, timezone

from app.models import AlertEventType, ShipmentStatus
from app.services.algorithms.geofence_service import GeofenceService

T0 = datetime(2026, 12, 8, 6, 0, tzinfo=timezone.utc)
DHUNCHE = (28.1110, 85.2970)  # centre of the test customs yard
OUTSIDE = (28.1300, 85.3100)


async def test_customs_yard_enter_and_exit(session, redis, corridor_shipment):
    svc = GeofenceService(session, redis)

    ev = await svc.evaluate(corridor_shipment, *OUTSIDE, T0)
    assert not ev.events

    ev = await svc.evaluate(corridor_shipment, *DHUNCHE, T0 + timedelta(minutes=5))
    assert [e.event_type for e in ev.events] == [AlertEventType.ENTER_PORT]
    assert corridor_shipment.status == ShipmentStatus.AT_CUSTOMS

    ev = await svc.evaluate(corridor_shipment, *DHUNCHE, T0 + timedelta(minutes=6))
    assert not ev.events  # still inside: no duplicate alert

    ev = await svc.evaluate(corridor_shipment, *OUTSIDE, T0 + timedelta(hours=3))
    assert [e.event_type for e in ev.events] == [AlertEventType.EXIT_CUSTOMS]
    assert corridor_shipment.status == ShipmentStatus.IN_TRANSIT
    assert ev.events[0].details["status_to"] == "IN_TRANSIT"


async def test_destination_marks_delivered(session, redis, corridor_shipment):
    svc = GeofenceService(session, redis)
    ev = await svc.evaluate(corridor_shipment, 27.9690, 85.1850, T0)
    assert [e.event_type for e in ev.events] == [AlertEventType.ARRIVED_DESTINATION]
    assert corridor_shipment.status == ShipmentStatus.DELIVERED


async def test_remaining_distance_along_route_exceeds_great_circle(session, redis, corridor_shipment):
    svc = GeofenceService(session, redis)
    d = await svc.remaining_distance(corridor_shipment, *DHUNCHE)
    assert 45 < d.great_circle_km < 55
    assert d.along_route_km > d.great_circle_km
    offset = await svc.distance_to_route_m(corridor_shipment, *DHUNCHE)
    assert offset < 1.0
