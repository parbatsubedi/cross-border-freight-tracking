from datetime import datetime, timezone

from app.services.algorithms.geodesy import haversine_m
from scripts.seed_data import CORRIDOR
from scripts.simulate_trip import RoutePath, plan_trip

T0 = datetime(2026, 12, 1, 0, 0, tzinfo=timezone.utc)


def test_route_path_interpolates_along_corridor():
    path = RoutePath([(lon, lat) for lat, lon in CORRIDOR])
    assert path.at(0) == CORRIDOR[0] and path.at(path.length) == CORRIDOR[-1]
    mid = path.at(path.length / 2)
    assert 27.6 < mid[0] < 28.3


def test_plan_trip_has_customs_hold_landslide_and_excursion():
    path = RoutePath([(lon, lat) for lat, lon in CORRIDOR])
    fixes = plan_trip(path, T0, 60, 30, customs_h=2, landslide_h=3, cold_chain=True)
    stopped = [f for f in fixes if f.speed_kmh == 0]
    assert len(stopped) >= (2 + 3) * 60
    assert any(f.temperature_c and f.temperature_c > 8 for f in fixes)
    assert haversine_m(fixes[-1].lat, fixes[-1].lon, *CORRIDOR[-1]) < 300
    assert all(b.t > a.t for a, b in zip(fixes, fixes[1:]))
