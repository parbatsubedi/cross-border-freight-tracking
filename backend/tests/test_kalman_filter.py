import math
import uuid
from datetime import datetime, timedelta, timezone

import numpy as np

from app.services.algorithms.geodesy import haversine_m, metres_per_degree
from app.services.algorithms.kalman_filter import ExtendedKalmanFilter, GPSKalmanService


def _track(n=120, speed_mps=10.0, noise_m=15.0, seed=3):
    """Straight NE track near Dhunche at constant speed with Gaussian GPS noise."""
    rng = np.random.default_rng(seed)
    lat0, lon0 = 28.11, 85.29
    m_lat, m_lon = metres_per_degree(lat0)
    heading = math.radians(45)
    truth, noisy = [], []
    for k in range(n):
        d = speed_mps * k * 5  # one fix every 5 s
        lat = lat0 + d * math.cos(heading) / m_lat
        lon = lon0 + d * math.sin(heading) / m_lon
        truth.append((lat, lon))
        noisy.append((lat + rng.normal(0, noise_m) / m_lat, lon + rng.normal(0, noise_m) / m_lon))
    return truth, noisy


def _hairpins(n=240, v=4.5, radius=35.0, straight=300.0, noise_m=15.0, seed=5):
    """Serpentine mountain road: 180-degree turns of ``radius`` metres joined by straights, fix every 5 s."""
    rng = np.random.default_rng(seed)
    m_lat, m_lon = metres_per_degree(28.0)
    x = y = heading = 0.0
    sign = 1
    truth = []
    while len(truth) < n:
        for kind, length in (("s", straight), ("t", math.pi * radius)):
            for _ in range(int(length / v)):
                if kind == "t":
                    heading += sign * v / radius
                x, y = x + v * math.sin(heading), y + v * math.cos(heading)
                truth.append((28.0 + y / m_lat, 85.0 + x / m_lon))
            if kind == "t":
                sign = -sign
    truth = truth[: n * 5 : 5]
    noisy = [(a + rng.normal(0, noise_m) / m_lat, b + rng.normal(0, noise_m) / m_lon) for a, b in truth]
    return truth, noisy


def _run(truth, noisy, speed_kmh):
    ekf = ExtendedKalmanFilter()
    raw_err, filt_err, speeds, outliers = [], [], [], 0
    for k, ((tl, tn), (zl, zn)) in enumerate(zip(truth, noisy)):
        r = ekf.step(zl, zn, 1_700_000_000 + 5 * k, speed_kmh=speed_kmh)
        outliers += r.is_outlier
        if k >= 10:  # after convergence
            raw_err.append(haversine_m(tl, tn, zl, zn))
            filt_err.append(haversine_m(tl, tn, r.filtered_lat, r.filtered_lon))
            speeds.append(r.estimated_speed_kmh)
    rmse = lambda e: float(np.sqrt(np.mean(np.square(e))))  # noqa: E731
    return rmse(filt_err) / rmse(raw_err), float(np.mean(speeds)), outliers


def test_ekf_reduces_error_and_estimates_speed_on_straight():
    ratio, mean_speed, outliers = _run(*_track(), speed_kmh=36.0)
    assert ratio < 0.8
    assert abs(mean_speed - 36.0) < 3.0
    assert outliers == 0


def test_ekf_follows_hairpins_without_false_rejections():
    ratio, _, outliers = _run(*_hairpins(), speed_kmh=16.2)
    assert ratio < 0.9
    assert outliers == 0


def test_ekf_rejects_multipath_spike():
    truth, noisy = _track(n=40, noise_m=5.0)
    ekf = ExtendedKalmanFilter()
    m_lat, _ = metres_per_degree(28.11)
    for k in range(30):
        ekf.step(*noisy[k], 1_700_000_000 + 5 * k, accuracy_m=5.0)
    spike = (noisy[30][0] + 400 / m_lat, noisy[30][1])  # 400 m canyon-wall reflection
    r = ekf.step(*spike, 1_700_000_000 + 150, accuracy_m=5.0)
    assert r.is_outlier
    assert haversine_m(r.filtered_lat, r.filtered_lon, *truth[30]) < 30


def test_ekf_reinitialises_after_persistent_jump():
    ekf = ExtendedKalmanFilter()
    for k in range(10):
        ekf.step(28.11, 85.29, 1000 + k)
    results = [ekf.step(28.20, 85.29, 1100 + k) for k in range(5)]
    assert results[-1].reinitialized
    assert abs(results[-1].filtered_lat - 28.20) < 1e-9


def test_altitude_jitter_suppressed():
    rng = np.random.default_rng(0)
    ekf = ExtendedKalmanFilter()
    out = []
    for k in range(60):
        r = ekf.step(28.11, 85.29, 1000 + 5 * k, altitude_m=1950 + rng.normal(0, 20))
        out.append(r.filtered_altitude_m)
    assert np.std(out[20:]) < 8
    r = ekf.step(28.11, 85.29, 1000 + 5 * 61, altitude_m=2600)  # spike
    assert abs(r.filtered_altitude_m - 1950) < 30


async def test_service_persists_state_in_redis(redis):
    svc = GPSKalmanService(redis)
    dev = uuid.uuid4()
    t0 = datetime(2026, 12, 8, 6, 0, tzinfo=timezone.utc)
    first = await svc.process(dev, 28.11, 85.29, t0)
    assert first.reinitialized
    second = await svc.process(dev, 28.1101, 85.2901, t0 + timedelta(seconds=5))
    assert not second.reinitialized
    assert await redis.exists(f"ekf:state:{dev}")
    late = await svc.process(dev, 28.2, 85.3, t0)
    assert late.out_of_order
