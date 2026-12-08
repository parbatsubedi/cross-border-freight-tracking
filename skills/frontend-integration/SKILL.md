---
name: frontend-integration
description: Build or extend the Next.js frontend (dashboard and driver mobile web app) against the backend API, including typed client generation, auth, maps and i18n.
---

# Frontend integration (Next.js in `frontend/`)

## Contract
- OpenAPI: `http://localhost:8000/api/v1/openapi.json`; interactive docs: `/api/v1/docs`.
- Generate types instead of hand-writing them:
  `npx openapi-typescript http://localhost:8000/api/v1/openapi.json -o src/lib/api/schema.d.ts`
  and call the API with `openapi-fetch`. Regenerate after any backend API change.
- Base URL from `NEXT_PUBLIC_API_URL` (default `http://localhost:8000/api/v1`). CORS allows
  `http://localhost:3000` (`CORS_ORIGINS` setting).

## Auth
`POST /auth/login` → `access_token` (+ `user` with `role`, `preferred_lang`). Send
`Authorization: Bearer`. On 401, clear the session and redirect to login. Route by role:
`SME_OWNER`/`AGENT`/`ADMIN` → dashboard; `DRIVER` → driver app.

## Screens → endpoints
| Screen | Endpoints |
|---|---|
| Dashboard | `GET /shipments?status=&q=`, `GET /alerts?since=` |
| Live map | `GET /shipments/{id}/tracking` + WebSocket `/ws/shipments/{id}?token=`, `GET /shipments/{id}/track`, `GET /shipments/{id}` (`planned_route`), `GET /geofences/geojson` |
| Timeline | `GET /shipments/{id}/alerts` |
| Driver app | `navigator.geolocation.watchPosition` → `POST /telemetry`; buffer in IndexedDB offline → `POST /telemetry/batch` with `is_offline_sync=true` |
| Admin | `/companies`, `/users`, `/devices`, `/geofences` |

## Maps & i18n
- Use Leaflet or MapLibre with OpenStreetMap tiles. GeoJSON is `[lon, lat]`; point fields are `latitude`/`longitude`.
- Draw raw vs filtered track (`raw_latitude` vs `latitude`) to visualise EKF denoising.
- Languages: `en`, `ne` (Nepali, Devanagari), `zh` (Simplified Chinese) from `user.preferred_lang`;
  change via `PATCH /auth/me`. Translate enum values (statuses, alert types) in the UI, not in the API.
