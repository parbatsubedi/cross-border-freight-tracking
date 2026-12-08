"""Drive a simulated truck along a shipment's planned route through the real telemetry API.

Generates realistic GPS (noise, occasional multipath spikes), a customs hold at the start,
an optional landslide stop, and cold-chain readings with one excursion, then posts them to
``/api/v1/telemetry`` with the device ingest key — exercising the full pipeline and WebSockets.

Live demo (watch it on the dashboard map; positions advance ``--speedup`` x faster than real time):

    docker compose exec backend python -m scripts.simulate_trip live NPL-CN-2026 --speedup 30

Historical trip (creates a new delivered demo shipment; feeds analytics and ETA history training):

    docker compose exec backend python -m scripts.simulate_trip history --customs-hours 4 --landslide-hours 3
"""

from __future__ import annotations

import argparse
import asyncio
import random
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import httpx
from geoalchemy2.shape import to_shape
from sqlalchemy import select

from app.core.config import settings
from app.core.database import AsyncSessionLocal, engine
from app.models import Company, Device, DeviceType, Shipment, ShipmentLeg, ShipmentStatus
from app.services.algorithms.geodesy import haversine_m, metres_per_degree

API = "http://localhost:8000/api/v1"


@dataclass
class Fix:
    lat: float
    lon: float
    speed_kmh: float
    t: datetime
    temperature_c: float | None = None
    humidity_pct: float | None = None


class RoutePath:
    def __init__(self, coords: list[tuple[float, float]]):  # (lon, lat)
        self.pts = [(lat, lon) for lon, lat in coords]
        self.cum = [0.0]
        for a, b in zip(self.pts, self.pts[1:]):
            self.cum.append(self.cum[-1] + haversine_m(*a, *b))
        self.length = self.cum[-1]

    def at(self, d: float) -> tuple[float, float]:
        d = min(max(d, 0.0), self.length)
        for i in range(1, len(self.cum)):
            if self.cum[i] >= d:
                seg = self.cum[i] - self.cum[i - 1] or 1.0
                f = (d - self.cum[i - 1]) / seg
                (la, lo), (lb, lob) = self.pts[i - 1], self.pts[i]
                return la + f * (lb - la), lo + f * (lob - lo)
        return self.pts[-1]


def noisy(lat: float, lon: float, sigma_m: float, rng: random.Random) -> tuple[float, float]:
    m_lat, m_lon = metres_per_degree(lat)
    if rng.random() < 0.02:  # canyon-wall multipath spike
        sigma_m *= 25
    return lat + rng.gauss(0, sigma_m) / m_lat, lon + rng.gauss(0, sigma_m) / m_lon


def plan_trip(path: RoutePath, start: datetime, interval_s: float, speed_kmh: float, customs_h: float,
              landslide_h: float, cold_chain: bool, seed: int = 1) -> list[Fix]:
    rng = random.Random(seed)
    fixes: list[Fix] = []
    t, d = start, 0.0
    landslide_at = path.length * 0.45
    landslide_done = landslide_h <= 0
    excursion = (path.length * 0.25, path.length * 0.30)

    def reading() -> tuple[float | None, float | None]:
        if not cold_chain:
            return None, None
        temp = 5.0 + rng.gauss(0, 0.4) + (4.5 if excursion[0] <= d <= excursion[1] else 0.0)
        return round(temp, 2), round(60 + rng.gauss(0, 3), 1)

    def stop(hours: float) -> None:
        nonlocal t
        for _ in range(int(hours * 3600 / interval_s)):
            lat, lon = noisy(*path.at(d), 6, rng)
            fixes.append(Fix(lat, lon, 0.0, t, *reading()))
            t += timedelta(seconds=interval_s)

    stop(customs_h)
    while d < path.length:
        if not landslide_done and d >= landslide_at:
            stop(landslide_h)
            landslide_done = True
        v = max(5.0, rng.gauss(speed_kmh, 6))
        d += v / 3.6 * interval_s
        lat, lon = noisy(*path.at(d), 12, rng)
        fixes.append(Fix(lat, lon, round(v, 1), t, *reading()))
        t += timedelta(seconds=interval_s)
    stop(0.25)  # arrive and park at the destination
    return fixes


def payload(identifier: str, f: Fix, offline: bool) -> dict:
    p = {"device_identifier": identifier, "latitude": f.lat, "longitude": f.lon, "recorded_at": f.t.isoformat(),
         "speed_kmh": f.speed_kmh, "accuracy_m": 12, "battery_level": 80, "is_offline_sync": offline}
    if f.temperature_c is not None:
        p |= {"temperature_c": f.temperature_c, "humidity_pct": f.humidity_pct}
    return p


async def _load(tracking_code: str) -> tuple[Shipment, ShipmentLeg | None, str | None]:
    async with AsyncSessionLocal() as s:
        shp = (await s.scalars(select(Shipment).where(Shipment.tracking_code == tracking_code))).one()
        leg = next((l for l in shp.legs if l.started_at and l.ended_at is None), None) or (shp.legs[-1] if shp.legs else None)
        ident = (await s.get(Device, leg.device_id)).device_identifier if leg and leg.device_id else None
        return shp, leg, ident


async def _ensure_started(tracking_code: str) -> None:
    """Start the last leg now if no leg is active (e.g. the seeded NPL-CN-3051)."""
    async with AsyncSessionLocal() as s:
        shp = (await s.scalars(select(Shipment).where(Shipment.tracking_code == tracking_code))).one()
        if not any(l.started_at and l.ended_at is None for l in shp.legs) and shp.legs:
            now = datetime.now(timezone.utc)
            for leg in shp.legs[:-1]:
                leg.started_at = leg.started_at or now - timedelta(hours=1)
                leg.ended_at = leg.ended_at or now - timedelta(minutes=1)
            shp.legs[-1].started_at = now - timedelta(seconds=5)
            if shp.status == ShipmentStatus.CREATED:
                shp.status = ShipmentStatus.IN_TRANSIT
            await s.commit()


async def _create_history_shipment(start: datetime) -> tuple[str, str, list[tuple[float, float]]]:
    async with AsyncSessionLocal() as s:
        template = (await s.scalars(select(Shipment).where(Shipment.tracking_code == "NPL-CN-2026"))).one()
        importer = await s.get(Company, template.importer_id)
        tag = uuid.uuid4().hex[:6].upper()
        device = Device(device_identifier=f"SIM-{tag}", device_type=DeviceType.IOT_TRACKER, company_id=importer.company_id)
        s.add(device)
        await s.flush()
        shp = Shipment(
            importer_id=importer.company_id, clearing_agent_id=template.clearing_agent_id,
            tracking_code=f"SIM-CN-{tag}", cargo_description="Simulated historical trip - general cargo",
            origin_name=template.origin_name, destination_name=template.destination_name,
            origin_location=template.origin_location, destination_location=template.destination_location,
            planned_route=template.planned_route, status=ShipmentStatus.IN_TRANSIT,
            legs=[ShipmentLeg(leg_sequence=1, device_id=device.device_id, vehicle_plate_no=f"BA 9 KHA {tag[:4]}",
                              driver_name="Simulated Driver", started_at=start - timedelta(minutes=1))],
        )
        s.add(shp)
        await s.commit()
        coords = list(to_shape(template.planned_route).coords)
        return shp.tracking_code, device.device_identifier, coords


async def run(args) -> None:
    headers = {"X-Device-Key": settings.DEVICE_INGEST_KEY}
    try:
        if args.mode == "history":
            interval = args.interval or 60
            # Leave margin so the whole trip lies in the past.
            start = datetime.now(timezone.utc) - timedelta(hours=args.customs_hours + args.landslide_hours + 8)
            code, ident, coords = await _create_history_shipment(start)
            fixes = plan_trip(RoutePath(coords), start, interval, args.speed_kmh, args.customs_hours,
                              args.landslide_hours, False, seed=args.seed)
            async with httpx.AsyncClient(base_url=args.api, timeout=120, headers=headers) as c:
                for i in range(0, len(fixes), 200):
                    chunk = [payload(ident, f, True) for f in fixes[i:i + 200]]
                    r = await c.post("/telemetry/batch", json={"points": chunk})
                    r.raise_for_status()
                last = r.json()["results"][-1]
            print(f"{code}: {len(fixes)} fixes replayed, final status {last['shipment_status']}")
            return

        await _ensure_started(args.tracking_code)
        shp, leg, ident = await _load(args.tracking_code)
        if ident is None:
            raise SystemExit("Shipment has no device on its active leg")
        coords = list(to_shape(shp.planned_route).coords)
        interval = args.interval or 3
        sim_step = interval * args.speedup
        fixes = plan_trip(RoutePath(coords), datetime.now(timezone.utc), sim_step, args.speed_kmh,
                          args.customs_hours, args.landslide_hours, shp.cold_chain_enabled, seed=args.seed)
        print(f"Driving {args.tracking_code} with {ident}: {len(fixes)} fixes every {interval}s "
              f"({args.speedup}x). Ctrl+C to stop.")
        async with httpx.AsyncClient(base_url=args.api, timeout=30, headers=headers) as c:
            for i, f in enumerate(fixes):
                f.t = datetime.now(timezone.utc)
                r = await c.post("/telemetry", json=payload(ident, f, False))
                if r.status_code != 201:
                    print("error", r.status_code, r.text)
                    break
                body = r.json()
                alerts = ", ".join(a["event_type"] for a in body["alerts"])
                print(f"[{i + 1}/{len(fixes)}] {body['shipment_status']:<10} "
                      f"{body['remaining_distance_km'] or 0:7.2f} km  {alerts}")
                if body["shipment_status"] == "DELIVERED":
                    break
                time.sleep(interval)
    finally:
        await engine.dispose()


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("mode", choices=["live", "history"])
    p.add_argument("tracking_code", nargs="?", default="NPL-CN-2026", help="live mode: shipment to drive")
    p.add_argument("--api", default=API)
    p.add_argument("--interval", type=float, help="seconds between fixes (live: wall clock; history: simulated)")
    p.add_argument("--speedup", type=float, default=30.0, help="live mode: simulated seconds per wall-clock second")
    p.add_argument("--speed-kmh", type=float, default=30.0)
    p.add_argument("--customs-hours", type=float, default=0.0)
    p.add_argument("--landslide-hours", type=float, default=0.0)
    p.add_argument("--seed", type=int, default=1)
    args = p.parse_args()
    if args.mode == "history" and args.customs_hours == 0 and args.landslide_hours == 0:
        args.customs_hours, args.landslide_hours = 4.0, 2.5
    asyncio.run(run(args))


if __name__ == "__main__":
    main()
