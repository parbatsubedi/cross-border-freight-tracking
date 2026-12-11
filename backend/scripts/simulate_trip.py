"""Drive a simulated truck from the command line (same engine as the web app's Demo simulator).

For demonstrations without a GPS tracker. Fixes go through the real tracking pipeline (EKF, map
matching, geofences, anomaly detection, cold chain, ETA) and the live WebSocket channel, so an
open shipment page in the browser updates as the truck moves. The web app offers the same thing
under *Administration -> Demo simulator* (admin login).

Live demo: the whole trip, including a 3 h customs hold, plays in about ``--minutes`` minutes:

    docker compose exec backend python -m scripts.simulate_trip live NPL-CN-2026 --minutes 5
    docker compose exec backend python -m scripts.simulate_trip live NPL-CN-3051 --minutes 5 --landslide-hours 3

Historical trip (creates a new delivered ``SIM-CN-...`` shipment; feeds analytics and ETA history training):

    docker compose exec backend python -m scripts.simulate_trip history --seed 4

``live`` restarts the shipment's tracking from the origin (its last leg's earlier telemetry and
alerts are cleared). Re-run ``seed_data`` to reset the demo shipments completely.
"""

from __future__ import annotations

import argparse
import asyncio

from sqlalchemy import select

from app.core.database import AsyncSessionLocal, engine, redis_client
from app.models import Shipment
from app.services import demo_simulator as sim


async def _shipment_id(tracking_code: str):
    async with AsyncSessionLocal() as s:
        shp = (await s.scalars(select(Shipment).where(Shipment.tracking_code == tracking_code.upper()))).one_or_none()
        if shp is None:
            raise SystemExit(f"No shipment with tracking code {tracking_code}")
        return shp.shipment_id


def _status(run_: sim.SimulationRun) -> str:
    return run_.shipment_status.value if run_.shipment_status else "-"


async def run(args) -> None:
    sc = sim.Scenario(
        duration_minutes=args.minutes, interval_seconds=args.interval, speed_kmh=args.speed_kmh,
        customs_hold_hours=args.customs_hours, landslide_hours=args.landslide_hours,
        route_deviation=not args.no_deviation, door_tamper=not args.no_tamper,
        temperature_excursion=not args.no_excursion, gps_spikes=not args.no_spikes, seed=args.seed,
    )
    try:
        shipment_id = await _shipment_id(args.tracking_code)
        async with AsyncSessionLocal() as s:
            if args.mode == "history":
                run_ = await sim.prepare_history(s, shipment_id, sc)
            else:
                run_ = await sim.prepare_live(s, redis_client, shipment_id, sc)
        if args.mode == "live":
            print(f"Driving {run_.tracking_code} with {run_.device_identifier}: {run_.fixes_total} fixes every "
                  f"{sc.interval_seconds:g}s, {run_.simulated_hours} h of trip at {run_.speedup}x. Ctrl+C to stop.")
        task = asyncio.create_task(sim.drive(run_, AsyncSessionLocal, redis_client))
        last = -1
        while not task.done():
            await asyncio.sleep(1 if args.mode == "live" else 0.5)
            if args.mode == "live" and run_.fixes_sent != last:
                last = run_.fixes_sent
                alerts = ", ".join(f"{k} x{v}" for k, v in run_.alerts.items())
                print(f"[{run_.fixes_sent}/{run_.fixes_total}] {_status(run_):<10} "
                      f"{run_.remaining_distance_km or 0:7.2f} km  {alerts}")
        await task
        if run_.state == "failed":
            raise SystemExit(f"Simulation failed: {run_.error}")
        print(f"{run_.tracking_code}: {run_.fixes_sent} fixes, final status {_status(run_)}, "
              f"alerts {dict(run_.alerts)}")
    finally:
        await redis_client.aclose()
        await engine.dispose()


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("mode", choices=["live", "history"])
    p.add_argument("tracking_code", nargs="?", default="NPL-CN-2026",
                   help="live: shipment to drive; history: shipment whose route is copied")
    p.add_argument("--minutes", type=float, default=5.0, help="live: real minutes the whole trip takes")
    p.add_argument("--interval", type=float, default=2.0, help="live: real seconds between fixes")
    p.add_argument("--speed-kmh", type=float, default=35.0)
    p.add_argument("--customs-hours", type=float, default=None, help="hold at the first customs yard (default 3, history 4)")
    p.add_argument("--landslide-hours", type=float, default=None, help="unscheduled stop at 45%% (default 0, history 2.5)")
    p.add_argument("--no-deviation", action="store_true", help="skip the ~1.5 km detour")
    p.add_argument("--no-tamper", action="store_true", help="skip the container-door opening")
    p.add_argument("--no-excursion", action="store_true", help="skip the cold-chain temperature excursion")
    p.add_argument("--no-spikes", action="store_true", help="no multipath GPS spikes")
    p.add_argument("--seed", type=int, default=1)
    args = p.parse_args()
    history = args.mode == "history"
    if args.customs_hours is None:
        args.customs_hours = 4.0 if history else 3.0
    if args.landslide_hours is None:
        args.landslide_hours = 2.5 if history else 0.0
    try:
        asyncio.run(run(args))
    except KeyboardInterrupt:
        print("Stopped.")


if __name__ == "__main__":
    main()
