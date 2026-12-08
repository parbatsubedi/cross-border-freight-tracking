"""Idempotent development seed for the Nepal–China corridor.

Run inside the backend container:

    docker compose exec backend python -m scripts.seed_data

Creates (or updates in place):
* Kathmandu SME importer + Bhaktapur clearing agent companies, with one login each
  and a driver account (password from ``SEED_DEFAULT_PASSWORD``, default ``Freight@2026``)
* Circular polygon geofences around real approximate coordinates:
  Rasuwagadhi Dry Port & Customs Yard, Chobhar Dry Port, Bhaktapur Test Zone
* Test device ``TEST-PHONE-01`` and active shipment ``NPL-CN-2026`` with two legs
  (Gyirong -> Rasuwagadhi completed; Rasuwagadhi -> Chobhar in progress) and the
  Pasang Lhamu Highway corridor as its planned route.
"""

import asyncio
import math
import os
from datetime import datetime, timedelta, timezone

from geoalchemy2.shape import from_shape
from shapely.geometry import LineString, Point, Polygon
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import AsyncSessionLocal, engine, redis_client
from app.core.security import hash_password
from app.models import (
    Company,
    CompanyType,
    Device,
    DeviceType,
    Geofence,
    Language,
    Shipment,
    ShipmentLeg,
    ShipmentStatus,
    User,
    UserRole,
    ZoneType,
)
from app.services.algorithms.geodesy import metres_per_degree

SRID = 4326
DEFAULT_PASSWORD = os.getenv("SEED_DEFAULT_PASSWORD", "Freight@2026")

# (name, zone type, centre lat, centre lon, radius m)
GEOFENCES = [
    ("Rasuwagadhi Dry Port & Customs Yard", ZoneType.CUSTOMS_YARD, 28.2775, 85.3780, 400),
    ("Chobhar Dry Port, Kathmandu", ZoneType.DESTINATION, 27.6615, 85.2910, 500),
    ("Bhaktapur Test Zone", ZoneType.CUSTOMS_YARD, 27.6710, 85.4298, 400),
]

# Pasang Lhamu Highway corridor, Rasuwagadhi -> Chobhar (lat, lon), approximate waypoints.
CORRIDOR = [
    (28.2775, 85.3780),  # Rasuwagadhi
    (28.2560, 85.3730),  # Timure
    (28.1600, 85.3450),  # Syafrubesi
    (28.1110, 85.2970),  # Dhunche
    (27.9690, 85.1850),  # Betrawati
    (27.8950, 85.1600),  # Bidur (Trishuli)
    (27.8100, 85.2500),  # Kakani / Ranipauwa
    (27.7340, 85.3020),  # Balaju
    (27.6930, 85.2810),  # Kalanki
    (27.6615, 85.2910),  # Chobhar
]
ORIGIN = (28.8540, 85.2980)  # Gyirong (Kerung), Tibet AR, China


def circle_polygon(lat: float, lon: float, radius_m: float, vertices: int = 32) -> Polygon:
    m_lat, m_lon = metres_per_degree(lat)
    ring = [
        (lon + radius_m * math.cos(a) / m_lon, lat + radius_m * math.sin(a) / m_lat)
        for a in (2 * math.pi * i / vertices for i in range(vertices))
    ]
    return Polygon(ring + [ring[0]])


async def upsert(session: AsyncSession, model, lookup: dict, values: dict):
    obj = (await session.scalars(select(model).filter_by(**lookup))).one_or_none()
    if obj is None:
        obj = model(**lookup, **values)
        session.add(obj)
    else:
        for k, v in values.items():
            setattr(obj, k, v)
    await session.flush()
    return obj


async def seed() -> None:
    now = datetime.now(timezone.utc).replace(microsecond=0)
    async with AsyncSessionLocal() as session:
        importer = await upsert(
            session, Company, {"pan_vat_no": "600000001"},
            {"name": "Kathmandu Demo Traders Pvt. Ltd.", "company_type": CompanyType.IMPORTER},
        )
        agent = await upsert(
            session, Company, {"pan_vat_no": "600000002"},
            {"name": "Bhaktapur Demo Clearing Agency Pvt. Ltd.", "company_type": CompanyType.CLEARING_AGENT},
        )

        pwd = hash_password(DEFAULT_PASSWORD)
        users = [
            ("+9779800000000", "Platform Admin", UserRole.ADMIN, None, Language.EN),
            ("+9779800000001", "Sita Shrestha", UserRole.SME_OWNER, importer.company_id, Language.NE),
            ("+9779800000002", "Hari Prajapati", UserRole.AGENT, agent.company_id, Language.NE),
            ("+9779800000003", "Ram Bahadur Tamang", UserRole.DRIVER, None, Language.NE),
        ]
        for phone, name, role, company_id, lang in users:
            await upsert(
                session, User, {"phone_number": phone},
                {"full_name": name, "role": role, "company_id": company_id, "preferred_lang": lang, "password_hash": pwd},
            )

        for name, zone, lat, lon, radius in GEOFENCES:
            await upsert(
                session, Geofence, {"name": name},
                {"zone_type": zone, "boundary": from_shape(circle_polygon(lat, lon, radius), srid=SRID), "is_active": True},
            )

        device = await upsert(
            session, Device, {"device_identifier": "TEST-PHONE-01"},
            {"device_type": DeviceType.MOBILE_APP, "is_active": True, "company_id": importer.company_id},
        )

        shipment = await upsert(
            session, Shipment, {"tracking_code": "NPL-CN-2026"},
            {
                "importer_id": importer.company_id,
                "clearing_agent_id": agent.company_id,
                "cargo_description": "1x40ft container - solar inverters and lithium battery packs",
                "pragyapan_patra_no": "PP-2083-RSG-004521",
                "origin_name": "Gyirong (Kerung) Port, Tibet, China",
                "destination_name": "Chobhar Dry Port, Kathmandu",
                "origin_location": from_shape(Point(ORIGIN[1], ORIGIN[0]), srid=SRID),
                "destination_location": from_shape(Point(CORRIDOR[-1][1], CORRIDOR[-1][0]), srid=SRID),
                "planned_route": from_shape(LineString([(lon, lat) for lat, lon in CORRIDOR]), srid=SRID),
                "status": ShipmentStatus.IN_TRANSIT,
            },
        )

        legs = [
            (1, "Xizang F-27841", "Zhang Wei", "+8613800000001", now - timedelta(hours=30), now - timedelta(hours=6)),
            (2, "BA 2 KHA 4521", "Ram Bahadur Tamang", "+9779800000003", now - timedelta(hours=2), None),
        ]
        for seq, plate, driver, phone, started, ended in legs:
            await upsert(
                session, ShipmentLeg, {"shipment_id": shipment.shipment_id, "leg_sequence": seq},
                {
                    "device_id": device.device_id,
                    "vehicle_plate_no": plate,
                    "driver_name": driver,
                    "driver_phone": phone,
                    "started_at": started,
                    "ended_at": ended,
                },
            )
        await session.commit()

    # Fresh tracking state so the first fix after seeding starts clean.
    keys = [k async for k in redis_client.scan_iter(match="*") if k.split(":")[0] in {"ekf", "mapmatch", "geofence", "anomaly"}]
    if keys:
        await redis_client.delete(*keys)

    print("Seed complete.")
    print(f"  Logins (password: {DEFAULT_PASSWORD}):")
    for phone, name, role, *_ in users:
        print(f"    {role.value:<10} {phone}  {name}")
    print("  Shipment NPL-CN-2026 (IN_TRANSIT), device TEST-PHONE-01")
    print("  Geofences: " + ", ".join(g[0] for g in GEOFENCES))


async def main() -> None:
    try:
        await seed()
    finally:
        await redis_client.aclose()
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
