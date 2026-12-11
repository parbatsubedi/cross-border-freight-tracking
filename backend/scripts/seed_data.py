"""Idempotent development seed for the Nepal–China corridor.

Run inside the backend container:

    docker compose exec backend python -m scripts.seed_data

Creates (or updates in place):
* Kathmandu SME importer + Bhaktapur clearing agent companies, with one login each
  and a driver account (password from ``SEED_DEFAULT_PASSWORD``, default ``Freight@2026``)
* Circular polygon geofences around real approximate coordinates:
  Rasuwagadhi and Tatopani dry ports, Chobhar Dry Port, Bhaktapur Test Zone
* Test device ``TEST-PHONE-01`` and active shipment ``NPL-CN-2026`` with two legs
  (Gyirong -> Rasuwagadhi completed; Rasuwagadhi -> Chobhar in progress) and the
  Pasang Lhamu Highway corridor as its planned route.
* Cold-chain shipment ``NPL-CN-3051`` (2–8 °C vaccines) via Tatopani and the Araniko Highway,
  not yet started, tracked by ``TEST-REEFER-02``; driver Bikash Thapa (``+9779800000004``).
* Planned routes come from OSRM when the optional ``osrm`` service is running, else from
  approximate waypoints.
"""

import asyncio
import math
import os
from datetime import datetime, timedelta, timezone

import httpx
from geoalchemy2.shape import from_shape
from shapely.geometry import LineString, Point, Polygon
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import AsyncSessionLocal, engine, redis_client
from app.core.security import hash_password
from app.models import (
    AlertEvent,
    Company,
    CompanyType,
    Device,
    DeviceType,
    Geofence,
    Language,
    Shipment,
    ShipmentLeg,
    ShipmentStatus,
    TelemetryLog,
    User,
    UserRole,
    ZoneType,
)
from app.services.algorithms.geodesy import metres_per_degree

SRID = 4326
DEFAULT_PASSWORD = os.getenv("SEED_DEFAULT_PASSWORD", "Freight@2026")

# (name, zone type, centre lat, centre lon, radius m) — approximate real locations.
GEOFENCES = [
    ("Rasuwagadhi Dry Port & Customs Yard", ZoneType.CUSTOMS_YARD, 28.2775, 85.3780, 400),
    ("Tatopani (Larcha) Dry Port & Customs Yard", ZoneType.CUSTOMS_YARD, 27.9440, 85.9390, 400),
    ("Chobhar Dry Port, Kathmandu", ZoneType.DESTINATION, 27.6615, 85.2910, 500),
    ("Bhaktapur Test Zone", ZoneType.CUSTOMS_YARD, 27.6710, 85.4298, 400),
]

# Pasang Lhamu Highway corridor, Rasuwagadhi -> Chobhar (lat, lon), approximate waypoints.
CORRIDOR = [
    (28.2775, 85.3780),  # Rasuwagadhi
    (28.2560, 85.3730),  # Timure
    (28.2050, 85.3600),  # Thuman turn-off
    (28.1600, 85.3450),  # Syafrubesi
    (28.1110, 85.2970),  # Dhunche
    (28.0560, 85.2420),  # Ramche
    (28.0200, 85.2150),  # Kalikasthan
    (27.9690, 85.1850),  # Betrawati
    (27.8950, 85.1600),  # Bidur (Trishuli)
    (27.8500, 85.2050),  # Samundratar
    (27.8180, 85.2460),  # Ranipauwa
    (27.8100, 85.2500),  # Kakani
    (27.7700, 85.2900),  # Jitpur / Tokha
    (27.7340, 85.3020),  # Balaju
    (27.6930, 85.2810),  # Kalanki
    (27.6615, 85.2910),  # Chobhar
]

# Araniko Highway corridor, Tatopani -> Chobhar via Bhaktapur (passes the Bhaktapur Test Zone).
ARANIKO_CORRIDOR = [
    (27.9440, 85.9390),  # Tatopani (Larcha)
    (27.8600, 85.9100),  # Lamosanghu approach
    (27.7860, 85.8970),  # Barhabise
    (27.7000, 85.8360),  # Khadichaur
    (27.6380, 85.7060),  # Dolalghat
    (27.6200, 85.5550),  # Dhulikhel
    (27.6320, 85.5210),  # Banepa
    (27.6650, 85.4600),  # Sanga
    (27.6710, 85.4298),  # Bhaktapur
    (27.6780, 85.3490),  # Koteshwor
    (27.6580, 85.3240),  # Satdobato
    (27.6615, 85.2910),  # Chobhar
]
ORIGIN = (28.8540, 85.2980)  # Gyirong (Kerung), Tibet AR, China
ZHANGMU = (28.0000, 85.9800)  # Zhangmu, Tibet AR, China


def osrm_route(waypoints: list[tuple[float, float]]) -> list[tuple[float, float]] | None:
    """Road-following geometry (lon, lat) from OSRM when the optional service runs, else None."""
    if not settings.OSRM_BASE_URL:
        return None
    coords = ";".join(f"{lon},{lat}" for lat, lon in waypoints)
    try:
        r = httpx.get(f"{settings.OSRM_BASE_URL}/route/v1/driving/{coords}",
                      params={"overview": "full", "geometries": "geojson"}, timeout=5)
        r.raise_for_status()
        return [tuple(c) for c in r.json()["routes"][0]["geometry"]["coordinates"]]
    except (httpx.HTTPError, KeyError, IndexError, ValueError):
        return None


def route_line(waypoints: list[tuple[float, float]]) -> tuple[LineString, str]:
    road = osrm_route(waypoints)
    if road and len(road) >= 2:
        return LineString(road), "OSRM road geometry"
    return LineString([(lon, lat) for lat, lon in waypoints]), "approximate waypoints"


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
            ("+9779800000004", "Bikash Thapa", UserRole.DRIVER, None, Language.EN),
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

        rasuwa_route, rasuwa_src = route_line(CORRIDOR)
        araniko_route, araniko_src = route_line(ARANIKO_CORRIDOR)
        reefer = await upsert(
            session, Device, {"device_identifier": "TEST-REEFER-02"},
            {"device_type": DeviceType.IOT_TRACKER, "is_active": True, "company_id": importer.company_id},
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
                "planned_route": from_shape(rasuwa_route, srid=SRID),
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

        pharma = await upsert(
            session, Shipment, {"tracking_code": "NPL-CN-3051"},
            {
                "importer_id": importer.company_id,
                "clearing_agent_id": agent.company_id,
                "cargo_description": "Reefer container - vaccines and insulin (2-8 C)",
                "pragyapan_patra_no": None,
                "origin_name": "Zhangmu, Tibet, China",
                "destination_name": "Chobhar Dry Port, Kathmandu",
                "origin_location": from_shape(Point(ZHANGMU[1], ZHANGMU[0]), srid=SRID),
                "destination_location": from_shape(Point(ARANIKO_CORRIDOR[-1][1], ARANIKO_CORRIDOR[-1][0]), srid=SRID),
                "planned_route": from_shape(araniko_route, srid=SRID),
                "status": ShipmentStatus.CREATED,
                "cold_chain_enabled": True,
                "temp_min_c": 2.0,
                "temp_max_c": 8.0,
                "humidity_max_pct": 75.0,
            },
        )
        for seq, plate, driver, phone, started in [
            (1, "Xizang F-31907", "Li Qiang", "+8613800000002", None),
            (2, "BA 3 KHA 7788", "Bikash Thapa", "+9779800000004", None),
        ]:
            await upsert(
                session, ShipmentLeg, {"shipment_id": pharma.shipment_id, "leg_sequence": seq},
                {"device_id": reefer.device_id, "vehicle_plate_no": plate, "driver_name": driver,
                 "driver_phone": phone, "started_at": started, "ended_at": None},
            )
        # Reset the demo shipments' tracking history (e.g. after a demo simulator run).
        for shp in (shipment, pharma):
            shp.predicted_eta = None
        await session.execute(delete(AlertEvent).where(AlertEvent.shipment_id.in_([shipment.shipment_id, pharma.shipment_id])))
        await session.execute(delete(TelemetryLog).where(TelemetryLog.device_id.in_([device.device_id, reefer.device_id])))
        await session.commit()

    # Fresh tracking state so the first fix after seeding starts clean.
    keys = [
        k async for k in redis_client.scan_iter(match="*")
        if k.split(":")[0] in {"ekf", "mapmatch", "geofence", "anomaly", "coldchain"}
    ]
    if keys:
        await redis_client.delete(*keys)

    print("Seed complete.")
    print(f"  Logins (password: {DEFAULT_PASSWORD}):")
    for phone, name, role, *_ in users:
        print(f"    {role.value:<10} {phone}  {name}")
    print(f"  Shipment NPL-CN-2026 (IN_TRANSIT, Rasuwagadhi corridor, {rasuwa_src}), device TEST-PHONE-01")
    print(f"  Shipment NPL-CN-3051 (CREATED, cold chain, Tatopani/Araniko corridor, {araniko_src}), device TEST-REEFER-02")
    print("  Geofences: " + ", ".join(g[0] for g in GEOFENCES))


async def main() -> None:
    try:
        await seed()
    finally:
        await redis_client.aclose()
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
