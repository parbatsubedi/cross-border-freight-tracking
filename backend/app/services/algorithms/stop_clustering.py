"""DBSCAN stop-hotspot clustering.

Stopped fixes (speed below a threshold) from many trips are clustered with DBSCAN (Ester et
al., 1996) using the haversine metric on (lat, lon) in radians, so ``eps`` is a true ground
distance. Dense clusters reveal where trucks systematically wait: customs yards and dry ports
(sanctioned), but also landslide-prone stretches, police check-posts or informal stops
(unscheduled), which feed both the anomaly rules and the thesis's empirical bottleneck analysis.
DBSCAN needs no preset number of clusters and labels isolated stops as noise.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime

import numpy as np
from sklearn.cluster import DBSCAN

from app.services.algorithms.geodesy import EARTH_RADIUS_M, haversine_m

MAX_DWELL_GAP_SECONDS = 15 * 60  # consecutive stopped fixes further apart are separate visits


@dataclass(frozen=True)
class StopPoint:
    lat: float
    lon: float
    recorded_at: datetime
    device_id: uuid.UUID
    shipment_id: uuid.UUID


@dataclass
class StopCluster:
    latitude: float
    longitude: float
    radius_m: float
    n_points: int
    n_shipments: int
    total_dwell_minutes: float
    first_seen: datetime
    last_seen: datetime
    shipment_ids: set[uuid.UUID] = field(default_factory=set)


def cluster_stops(points: list[StopPoint], eps_m: float = 150.0, min_samples: int = 5) -> list[StopCluster]:
    """Cluster stopped fixes; returns clusters sorted by total dwell time (longest first)."""
    if len(points) < min_samples:
        return []
    coords = np.radians([[p.lat, p.lon] for p in points])
    labels = DBSCAN(eps=eps_m / EARTH_RADIUS_M, min_samples=min_samples, metric="haversine", algorithm="ball_tree").fit(
        coords
    ).labels_

    groups: dict[int, list[StopPoint]] = defaultdict(list)
    for label, p in zip(labels, points):
        if label != -1:
            groups[int(label)].append(p)

    clusters = []
    for members in groups.values():
        lat = float(np.mean([p.lat for p in members]))
        lon = float(np.mean([p.lon for p in members]))
        by_device: dict[uuid.UUID, list[datetime]] = defaultdict(list)
        for p in members:
            by_device[p.device_id].append(p.recorded_at)
        dwell = 0.0
        for times in by_device.values():
            times.sort()
            for a, b in zip(times, times[1:]):
                gap = (b - a).total_seconds()
                if gap <= MAX_DWELL_GAP_SECONDS:
                    dwell += gap
        ships = {p.shipment_id for p in members}
        clusters.append(
            StopCluster(
                latitude=lat,
                longitude=lon,
                radius_m=max(haversine_m(lat, lon, p.lat, p.lon) for p in members),
                n_points=len(members),
                n_shipments=len(ships),
                total_dwell_minutes=dwell / 60.0,
                first_seen=min(p.recorded_at for p in members),
                last_seen=max(p.recorded_at for p in members),
                shipment_ids=ships,
            )
        )
    return sorted(clusters, key=lambda c: c.total_dwell_minutes, reverse=True)
