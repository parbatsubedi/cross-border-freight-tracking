"""Shared helpers for the API tests (fixtures live in conftest.py)."""

from datetime import datetime, timedelta, timezone

PASSWORD = "Test@12345"
DHUNCHE_YARD = (28.1110, 85.2970)  # centre of the per-test customs yard geofence
TEST_DESTINATION = (27.9690, 85.1850)  # centre of the per-test destination geofence
OUTSIDE = (28.1300, 85.3100)  # on the corridor, outside every geofence


async def token(client, user) -> dict:
    """Log ``user`` in and return an Authorization header."""
    r = await client.post("/auth/login", json={"phone_number": user.phone_number, "password": PASSWORD})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def fix(device, lat: float, lon: float, at: datetime | None = None, **extra) -> dict:
    """A telemetry payload for ``device`` (defaults: now, stationary, 10 m accuracy)."""
    return {
        "device_identifier": device.device_identifier,
        "latitude": lat,
        "longitude": lon,
        "recorded_at": (at or datetime.now(timezone.utc)).isoformat(),
        "speed_kmh": 0,
        "accuracy_m": 10,
        **extra,
    }


def minutes_ago(n: float) -> datetime:
    return datetime.now(timezone.utc) - timedelta(minutes=n)
