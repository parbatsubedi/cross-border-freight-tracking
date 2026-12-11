"""Version 1 of the frontend-facing REST API, served as its own app at /api/v1 (docs: /api/v1/docs)."""

from fastapi import APIRouter

from app.api.v1 import alerts, analytics, auth, companies, demo, devices, driver, geofences, shipments, telemetry, users
from app.ws import live

api_router = APIRouter()
for module in (auth, shipments, telemetry, driver, alerts, analytics, geofences, devices, companies, users, demo):
    api_router.include_router(module.router)
api_router.include_router(live.router)
