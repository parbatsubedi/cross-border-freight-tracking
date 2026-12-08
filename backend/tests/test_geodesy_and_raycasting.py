import random

from shapely.geometry import Point

from app.services.algorithms.geodesy import haversine_m, vincenty_m
from app.services.algorithms.geofence_service import point_in_polygon
from scripts.seed_data import circle_polygon


def test_vincenty_reference_value():
    # Classic geodesy test case (Flinders Peak -> Buninyong): 54 972.271 m on WGS84-like ellipsoid.
    d = vincenty_m(-37.95103342, 144.42486789, -37.65282114, 143.92649554)
    assert abs(d - 54972.271) < 0.5


def test_haversine_close_to_vincenty_on_corridor():
    rasuwagadhi, chobhar = (28.2775, 85.3780), (27.6615, 85.2910)
    h, v = haversine_m(*rasuwagadhi, *chobhar), vincenty_m(*rasuwagadhi, *chobhar)
    assert 68_000 < v < 70_000
    assert abs(h - v) / v < 0.005


def test_ray_casting_matches_shapely():
    poly = circle_polygon(27.6710, 85.4298, 400)
    ring = list(poly.exterior.coords)
    rng = random.Random(1)
    for _ in range(500):
        lat = 27.6710 + rng.uniform(-0.006, 0.006)
        lon = 85.4298 + rng.uniform(-0.006, 0.006)
        assert point_in_polygon(lat, lon, ring) == poly.contains(Point(lon, lat))
