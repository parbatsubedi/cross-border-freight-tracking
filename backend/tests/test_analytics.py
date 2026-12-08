import uuid
from datetime import datetime, timedelta, timezone

import numpy as np
from geoalchemy2.shape import from_shape
from shapely.geometry import Point

from app.models import AlertEvent, AlertEventType, Device, DeviceType, ShipmentLeg, ShipmentStatus, TelemetryLog
from app.services.algorithms.eta_predictor import build_history_dataset, train_and_save
from app.services.algorithms.stop_clustering import StopPoint, cluster_stops
from app.services.analytics import GateEvent, customs_dwell_stats

T0 = datetime(2026, 7, 1, 6, 0, tzinfo=timezone.utc)


def test_dbscan_finds_two_hotspots_and_ignores_noise():
    rng = np.random.default_rng(0)
    dev, shp = uuid.uuid4(), uuid.uuid4()
    pts = []
    for k in range(30):  # landslide stop near Betrawati, ~40 m scatter, one fix per minute
        pts.append(StopPoint(27.9690 + rng.normal(0, 3e-4), 85.1850 + rng.normal(0, 3e-4), T0 + timedelta(minutes=k), dev, shp))
    for k in range(10):  # customs yard
        pts.append(StopPoint(28.2775 + rng.normal(0, 3e-4), 85.3780 + rng.normal(0, 3e-4), T0 + timedelta(hours=5, minutes=k), dev, shp))
    pts.append(StopPoint(28.0, 85.2, T0, dev, shp))  # isolated -> noise
    clusters = cluster_stops(pts, eps_m=150, min_samples=5)
    assert len(clusters) == 2
    assert clusters[0].n_points == 30 and abs(clusters[0].total_dwell_minutes - 29) < 1e-6
    assert clusters[0].radius_m < 200


def test_customs_dwell_pairs_entries_and_exits():
    g, s1, s2 = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    ev = [
        GateEvent(s1, g, "Yard", "enter", T0), GateEvent(s1, g, "Yard", "exit", T0 + timedelta(hours=4)),
        GateEvent(s2, g, "Yard", "enter", T0), GateEvent(s2, g, "Yard", "exit", T0 + timedelta(hours=10)),
        GateEvent(s1, g, "Yard", "enter", T0 + timedelta(days=1)),  # still inside
    ]
    [stats] = customs_dwell_stats(ev)
    assert stats.completed_visits == 2 and stats.in_progress == 1
    assert stats.mean_hours == 7 and stats.max_hours == 10


async def test_history_dataset_from_delivered_shipment(session, corridor_shipment, tmp_path):
    dev = Device(device_identifier=f"HIST-{uuid.uuid4().hex[:6]}", device_type=DeviceType.IOT_TRACKER)
    session.add(dev)
    await session.flush()
    session.add(ShipmentLeg(shipment_id=corridor_shipment.shipment_id, leg_sequence=1, device_id=dev.device_id,
                            started_at=T0, ended_at=T0 + timedelta(hours=6)))
    for k, (lat, lon) in enumerate([(28.2775, 85.3780), (28.1600, 85.3450), (27.9690, 85.1850)]):
        session.add(TelemetryLog(device_id=dev.device_id, raw_location=from_shape(Point(lon, lat), srid=4326),
                                 speed_kmh=25.0, recorded_at=T0 + timedelta(hours=k)))
    session.add(AlertEvent(shipment_id=corridor_shipment.shipment_id, event_type=AlertEventType.EXIT_CUSTOMS,
                           occurred_at=T0 + timedelta(minutes=30)))
    session.add(AlertEvent(shipment_id=corridor_shipment.shipment_id, event_type=AlertEventType.ARRIVED_DESTINATION,
                           occurred_at=T0 + timedelta(hours=5)))
    corridor_shipment.status = ShipmentStatus.DELIVERED
    await session.flush()

    X, y = await build_history_dataset(session)
    rows = [i for i in range(len(y)) if y[i] in (300.0, 240.0, 180.0)]
    assert len(rows) >= 3
    first = X[list(y).index(300.0)]
    assert first[4] == 1.0 and first[3] == 1.0  # customs pending at departure, July = monsoon
    assert first[0] > X[list(y).index(180.0)][0]  # remaining distance shrinks along the trip

    metrics = train_and_save(tmp_path, n_samples=2000, history=(X, y))
    assert metrics["n_history"] == len(y)
