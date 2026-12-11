"""OpenAPI metadata for the frontend API documentation at /api/v1/docs."""

DESCRIPTION = """
REST API consumed by the **Next.js web dashboard** (importers, clearing agents, admins) and the
**driver mobile web app** (English / नेपाली / 中文) of the Cross-Border Smart Freight Tracking &
Visibility Platform (China → Rasuwagadhi/Tatopani dry ports → Nepal Customs → Kathmandu).

## Authentication
1. `POST /auth/login` with `{"phone_number", "password"}` → `access_token`.
2. Send `Authorization: Bearer <access_token>` on every request.
   In this page, click **Authorize** and enter the phone number as *username*.
3. IoT trackers that cannot log in send `X-Device-Key` to the telemetry endpoints instead.

Dev seed logins (password `Freight@2026`): admin `+9779800000000`, SME owner `+9779800000001`,
clearing agent `+9779800000002`, driver `+9779800000003`.

## Typical frontend flows
| Screen | Calls |
|---|---|
| Dashboard | `GET /analytics/summary`, `GET /shipments`, `GET /alerts?since=…` |
| Analytics | `GET /analytics/stop-hotspots`, `GET /analytics/customs-dwell` |
| Live map | `GET /shipments/{id}/tracking` (poll), `GET /shipments/{id}/track`, `GET /geofences/geojson` |
| Shipment timeline | `GET /shipments/{id}/alerts` |
| Driver app | `GET /driver/assignments`, then `POST /telemetry` every 5–30 s, `POST /telemetry/batch` after regaining signal |
| Admin | `/companies`, `/users`, `/devices`, `/geofences` |
| Demo simulator | `POST /demo/simulations`, poll `GET /demo/simulations/{shipment_id}`, `POST /demo/history-trips` |

## Live updates (WebSocket)
Not listed below because OpenAPI cannot describe WebSockets:
* `ws://<host>/api/v1/ws/shipments/{shipment_id}?token=<jwt>` — every processed fix of one shipment
  (same fields as the `POST /telemetry` response plus `"type": "position"`), for the live map.
* `ws://<host>/api/v1/ws/alerts?token=<jwt>` — only messages that carry `alerts`, across all your shipments.

The server sends `{"type":"subscribed"}` first and `{"type":"ping"}` every 25 s when idle.
Close codes: `4401` invalid token, `4404` shipment not found / not visible.

## Conventions
* Coordinates: WGS84. Point fields use `latitude`/`longitude`; geometries are GeoJSON (`[lon, lat]`).
* Timestamps: ISO-8601 with timezone (UTC recommended).
* Lists return `{items, total, limit, offset}`.
* Errors return `{"detail": "..."}` (validation errors: FastAPI's list format, HTTP 422).
"""

TAGS = [
    {"name": "Auth", "description": "Login and own profile (language preference)."},
    {"name": "Shipments", "description": "Shipments, legs, live tracking, track history, timeline and ETA."},
    {"name": "Telemetry (driver app & IoT)", "description": "GPS ingestion running the EKF → map matching → geofencing → anomaly → ETA pipeline."},
    {"name": "Driver app", "description": "What the logged-in driver is assigned to (shipment, leg, device)."},
    {"name": "Alerts", "description": "Milestone and anomaly alert feed."},
    {"name": "Analytics", "description": "Dashboard KPIs, DBSCAN stop hotspots and customs dwell statistics."},
    {"name": "Geofences", "description": "Dry ports, customs yards, destinations and rest areas (GeoJSON polygons)."},
    {"name": "Devices", "description": "Clip-on IoT trackers and driver phones."},
    {"name": "Companies", "description": "Importers, exporters, forwarders and clearing agents."},
    {"name": "Users", "description": "Company user management."},
    {"name": "Demo simulator", "description": "Admin only: drive virtual trucks through the real pipeline for demos without GPS hardware."},
]
