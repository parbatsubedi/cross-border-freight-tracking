from datetime import datetime, timedelta, timezone

import pytest

from app.models import AlertEventType
from app.services.algorithms.anomaly_detector import AnomalyDetector, IsolationForestModel, behaviour_features
from app.services.algorithms.geofence_service import GeofenceService

T0 = datetime(2026, 12, 8, 4, 0, tzinfo=timezone.utc)  # 09:45 Nepal time
ON_ROUTE = (28.1600, 85.3450)  # Syafrubesi, on the corridor, outside any geofence


@pytest.fixture(scope="module")
def iforest(tmp_path_factory):
    model = IsolationForestModel(tmp_path_factory.mktemp("iforest"))
    model.train_and_save()
    return model


def test_isolation_forest_scores_night_stop_off_route_higher(iforest):
    normal, _ = iforest.score(behaviour_features(32, 0, 20, T0))
    night = datetime(2026, 12, 7, 20, 30, tzinfo=timezone.utc)  # 02:15 NPT
    odd, outlier = iforest.score(behaviour_features(0, 150, 900, night))
    assert odd > normal and outlier


async def test_long_stop_outside_geofence_alerts_once(session, redis, corridor_shipment, iforest):
    det = AnomalyDetector(session, redis, iforest)
    events = []
    for minutes in range(0, 140, 10):
        a = await det.evaluate(corridor_shipment, *ON_ROUTE, 0.0, T0 + timedelta(minutes=minutes), [], route_offset_m=0)
        events += a.events
    assert [e.event_type for e in events] == [AlertEventType.LONG_STOP_ANOMALY]
    assert events[0].details["stop_minutes"] > 120 or events[0].details["trigger"] == "isolation_forest"


async def test_long_stop_inside_customs_yard_is_not_anomalous(session, redis, corridor_shipment, iforest):
    geo = GeofenceService(session, redis)
    inside = await geo.containing(28.1110, 85.2970)
    assert inside
    det = AnomalyDetector(session, redis, iforest)
    for minutes in range(0, 300, 20):
        a = await det.evaluate(corridor_shipment, 28.1110, 85.2970, 0.0, T0 + timedelta(minutes=minutes), inside, 0)
        assert not a.events


async def test_route_deviation_requires_confirmation(session, redis, corridor_shipment, iforest):
    det = AnomalyDetector(session, redis, iforest)
    events = []
    for k in range(5):
        a = await det.evaluate(corridor_shipment, 28.17, 85.40, 30.0, T0 + timedelta(minutes=k), [], route_offset_m=1500)
        events += a.events
        if k < 2:
            assert not events
    assert [e.event_type for e in events] == [AlertEventType.ROUTE_DEVIATION]


async def test_tamper_alert_on_door_open_outside_zone(session, redis, corridor_shipment, iforest):
    det = AnomalyDetector(session, redis, iforest)
    await det.evaluate(corridor_shipment, *ON_ROUTE, 25.0, T0, [], 0, door_open=False)
    a = await det.evaluate(corridor_shipment, *ON_ROUTE, 0.0, T0 + timedelta(minutes=1), [], 0, door_open=True)
    assert [e.event_type for e in a.events] == [AlertEventType.TAMPER_ALERT]
    a = await det.evaluate(corridor_shipment, *ON_ROUTE, 0.0, T0 + timedelta(minutes=2), [], 0, door_open=True)
    assert not a.events
