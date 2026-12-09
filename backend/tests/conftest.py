"""Test fixtures.

Integration tests run against the real PostGIS and Redis of the compose stack:
* each test gets a DB connection inside a transaction that is rolled back afterwards;
* Redis uses logical DB 15 and is flushed after each test.
"""

import uuid
from collections.abc import AsyncGenerator
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from geoalchemy2.shape import from_shape
from redis.asyncio import Redis
from shapely.geometry import LineString, Point
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import settings
from app.core.database import get_db, get_redis
from app.core.security import hash_password
from app.main import api_v1, app
from app.models import (
    Company, CompanyType, Device, DeviceType, Geofence, Shipment, ShipmentLeg, ShipmentStatus, User, UserRole, ZoneType,
)
from scripts.seed_data import CORRIDOR, circle_polygon
from tests.support import PASSWORD

TEST_REDIS_URL = settings.REDIS_URL.rsplit("/", 1)[0] + "/15"


@pytest.fixture
async def redis() -> AsyncGenerator[Redis, None]:
    client = Redis.from_url(TEST_REDIS_URL, decode_responses=True)
    yield client
    await client.flushdb()
    await client.aclose()


@pytest.fixture
async def session() -> AsyncGenerator[AsyncSession, None]:
    engine = create_async_engine(settings.DATABASE_URL, poolclass=NullPool)
    async with engine.connect() as conn:
        trans = await conn.begin()
        s = AsyncSession(bind=conn, expire_on_commit=False, join_transaction_mode="create_savepoint")
        try:
            yield s
        finally:
            await s.close()
            await trans.rollback()
    await engine.dispose()


@pytest.fixture
async def corridor_shipment(session: AsyncSession) -> Shipment:
    """A shipment on the Pasang Lhamu corridor with a unique customs-yard and destination geofence."""
    tag = uuid.uuid4().hex[:8].upper()
    importer = Company(name=f"Test Importer {tag}", pan_vat_no=str(uuid.uuid4().int)[:9], company_type=CompanyType.IMPORTER)
    session.add(importer)
    await session.flush()
    shipment = Shipment(
        importer_id=importer.company_id,
        tracking_code=f"TST-CN-{tag}",
        cargo_description="test cargo",
        origin_name="Rasuwagadhi",
        destination_name="Chobhar",
        destination_location=from_shape(Point(CORRIDOR[-1][1], CORRIDOR[-1][0]), srid=4326),
        planned_route=from_shape(LineString([(lon, lat) for lat, lon in CORRIDOR]), srid=4326),
        status=ShipmentStatus.IN_TRANSIT,
    )
    session.add(shipment)
    # Test-only zones far from seeded ones (Dhunche) so seed data cannot interfere.
    session.add_all(
        [
            Geofence(name=f"Test Yard {tag}", zone_type=ZoneType.CUSTOMS_YARD,
                     boundary=from_shape(circle_polygon(28.1110, 85.2970, 300), srid=4326)),
            Geofence(name=f"Test Destination {tag}", zone_type=ZoneType.DESTINATION,
                     boundary=from_shape(circle_polygon(27.9690, 85.1850, 300), srid=4326)),
        ]
    )
    await session.flush()
    return shipment


@pytest.fixture
async def client(session, redis) -> AsyncGenerator[httpx.AsyncClient, None]:
    """HTTP client for the /api/v1 app, bound to the test transaction and test Redis DB."""

    async def _db():
        yield session

    async def _redis():
        return redis

    api_v1.dependency_overrides[get_db] = _db
    api_v1.dependency_overrides[get_redis] = _redis
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test/api/v1") as c:
        yield c
    api_v1.dependency_overrides.clear()


@pytest.fixture
async def world(session, corridor_shipment) -> dict:
    """Users, a device and an active leg around ``corridor_shipment``.

    owner (SME owner of the importer), driver (drives leg 2 with ``device``), outsider (SME owner of another
    importer), agent (a clearing agent company user), admin.
    """
    tag = uuid.uuid4().hex[:6]
    phone = lambda n: f"+97798{int(tag, 16) % 10**6:06d}{n}"  # noqa: E731
    other_co = Company(name=f"Other {tag}", pan_vat_no=str(uuid.uuid4().int)[:9], company_type=CompanyType.IMPORTER)
    agent_co = Company(name=f"Agent {tag}", pan_vat_no=str(uuid.uuid4().int)[:9], company_type=CompanyType.CLEARING_AGENT)
    session.add_all([other_co, agent_co])
    await session.flush()

    def user(n, name, role, company_id=None):
        return User(full_name=name, phone_number=phone(n), password_hash=hash_password(PASSWORD), role=role,
                    company_id=company_id)

    owner = user(1, "Owner", UserRole.SME_OWNER, corridor_shipment.importer_id)
    driver = user(2, "Driver", UserRole.DRIVER)
    outsider = user(3, "Outsider", UserRole.SME_OWNER, other_co.company_id)
    agent = user(4, "Agent", UserRole.AGENT, agent_co.company_id)
    admin = user(5, "Admin", UserRole.ADMIN)
    device = Device(device_identifier=f"TEST-{tag}", device_type=DeviceType.MOBILE_APP,
                    company_id=corridor_shipment.importer_id)
    session.add_all([owner, driver, outsider, agent, admin, device])
    await session.flush()
    session.add(ShipmentLeg(shipment_id=corridor_shipment.shipment_id, leg_sequence=2, device_id=device.device_id,
                            driver_phone=driver.phone_number, started_at=datetime.now(timezone.utc) - timedelta(hours=3)))
    await session.flush()
    return {"owner": owner, "driver": driver, "outsider": outsider, "agent": agent, "admin": admin,
            "device": device, "shipment": corridor_shipment, "agent_company": agent_co, "other_company": other_co}
