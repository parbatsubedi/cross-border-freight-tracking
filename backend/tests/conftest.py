"""Test fixtures.

Integration tests run against the real PostGIS and Redis of the compose stack:
* each test gets a DB connection inside a transaction that is rolled back afterwards;
* Redis uses logical DB 15 and is flushed after each test.
"""

import uuid
from collections.abc import AsyncGenerator

import pytest
from geoalchemy2.shape import from_shape
from redis.asyncio import Redis
from shapely.geometry import LineString, Point
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import settings
from app.models import Company, CompanyType, Geofence, Shipment, ShipmentStatus, ZoneType
from scripts.seed_data import CORRIDOR, circle_polygon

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
