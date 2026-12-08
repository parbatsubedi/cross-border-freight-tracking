"""Geodesic distance metrics: Haversine (spherical) and Vincenty (WGS84 ellipsoid).

Haversine is cheap and accurate to ~0.3 %, adequate for point-to-point odometry
between successive fixes. Vincenty's inverse formula on the WGS84 ellipsoid is
accurate to ~0.5 mm and is used where precision matters (e.g. thesis evaluation
of filter error). PostGIS ``ST_DistanceSphere`` corresponds to the Haversine model.
"""

import math

EARTH_RADIUS_M = 6_371_008.8  # IUGG mean radius

# WGS84 ellipsoid
_WGS84_A = 6_378_137.0
_WGS84_F = 1 / 298.257223563
_WGS84_B = (1 - _WGS84_F) * _WGS84_A


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in metres between two WGS84 coordinates (degrees)."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = phi2 - phi1
    dlmb = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlmb / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(min(1.0, math.sqrt(a)))


def vincenty_m(lat1: float, lon1: float, lat2: float, lon2: float, max_iter: int = 200, tol: float = 1e-12) -> float:
    """Ellipsoidal distance in metres (Vincenty inverse). Falls back to Haversine for near-antipodal points."""
    if lat1 == lat2 and lon1 == lon2:
        return 0.0
    U1 = math.atan((1 - _WGS84_F) * math.tan(math.radians(lat1)))
    U2 = math.atan((1 - _WGS84_F) * math.tan(math.radians(lat2)))
    L = math.radians(lon2 - lon1)
    lmb = L
    sinU1, cosU1, sinU2, cosU2 = math.sin(U1), math.cos(U1), math.sin(U2), math.cos(U2)

    for _ in range(max_iter):
        sin_l, cos_l = math.sin(lmb), math.cos(lmb)
        sin_sigma = math.hypot(cosU2 * sin_l, cosU1 * sinU2 - sinU1 * cosU2 * cos_l)
        if sin_sigma == 0:
            return 0.0
        cos_sigma = sinU1 * sinU2 + cosU1 * cosU2 * cos_l
        sigma = math.atan2(sin_sigma, cos_sigma)
        sin_alpha = cosU1 * cosU2 * sin_l / sin_sigma
        cos2_alpha = 1 - sin_alpha**2
        cos_2sm = cos_sigma - 2 * sinU1 * sinU2 / cos2_alpha if cos2_alpha != 0 else 0.0
        C = _WGS84_F / 16 * cos2_alpha * (4 + _WGS84_F * (4 - 3 * cos2_alpha))
        lmb_prev = lmb
        lmb = L + (1 - C) * _WGS84_F * sin_alpha * (
            sigma + C * sin_sigma * (cos_2sm + C * cos_sigma * (-1 + 2 * cos_2sm**2))
        )
        if abs(lmb - lmb_prev) < tol:
            break
    else:  # did not converge (near-antipodal)
        return haversine_m(lat1, lon1, lat2, lon2)

    u2 = cos2_alpha * (_WGS84_A**2 - _WGS84_B**2) / _WGS84_B**2
    A = 1 + u2 / 16384 * (4096 + u2 * (-768 + u2 * (320 - 175 * u2)))
    B = u2 / 1024 * (256 + u2 * (-128 + u2 * (74 - 47 * u2)))
    d_sigma = B * sin_sigma * (
        cos_2sm
        + B / 4 * (cos_sigma * (-1 + 2 * cos_2sm**2) - B / 6 * cos_2sm * (-3 + 4 * sin_sigma**2) * (-3 + 4 * cos_2sm**2))
    )
    return _WGS84_B * A * (sigma - d_sigma)


def metres_per_degree(lat_deg: float) -> tuple[float, float]:
    """Local scale factors ``(m per degree latitude, m per degree longitude)`` at a latitude."""
    phi = math.radians(lat_deg)
    m_lat = 111_132.92 - 559.82 * math.cos(2 * phi) + 1.175 * math.cos(4 * phi)
    m_lon = 111_412.84 * math.cos(phi) - 93.5 * math.cos(3 * phi)
    return m_lat, m_lon
