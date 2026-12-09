---
name: frontend-integration
description: Build or extend the Next.js frontend (dashboard, admin and driver mobile web app) against the backend API, including typed client generation, auth, maps, live WebSockets and i18n.
---

# Frontend integration (Next.js in `frontend/`)

Stack: Next.js 15 App Router, React 19, TypeScript, Tailwind v4, SWR, openapi-fetch, react-leaflet.

## Run
- Compose: `docker compose up -d frontend` → http://localhost:3000 (proxies `/api/v1` to `backend:8000`).
- Local: `cd frontend && npm install && npm run dev` (`BACKEND_URL` defaults to `http://localhost:8000`).
- Phone GPS needs a secure context: `npm run dev:https`.
- Before committing: `npm run typecheck && npm test && npm run build` (build also lints), and
  `npm run test:e2e` with the stack running. New pages get a Playwright spec; new logic a Vitest test.

## Contract
- After any backend API change: `npm run gen:api` (backend must be running) → `src/lib/api/schema.d.ts`.
- Call the API with `call(api.GET("/path", { params }))` from `src/lib/api/client.ts`; it throws
  `ApiError` (render with `<ErrorNote error=…/>`). Schema types: `S["ShipmentRead"]`.
- Response data turns GeoJSON tuples into `number[]`; map components accept structural types
  (`GeofenceLike`) rather than `S[...]` for geometry.
- Requests go to the same origin (`/api/v1`, Next rewrite) so no CORS is needed. WebSockets go
  directly to `:8000` (`src/lib/ws.ts`, override with `NEXT_PUBLIC_WS_URL`).

## Layout
| Path | Purpose |
|---|---|
| `src/lib/auth.tsx` | `useAuth()` session (token in localStorage), `isEditor`, `isAdmin` |
| `src/lib/i18n.tsx` | en/ne/zh dictionaries; `t("ns.key")`, `te(ENUM)`; add a key to **all three** languages |
| `src/lib/ws.ts` | `useLiveChannel(path, onMessage)` with reconnect |
| `src/components/ui.tsx` | Button, Card, Field, Input, Select, Table, Stat, ErrorNote… |
| `src/components/map/` | Leaflet maps, loaded via `next/dynamic` `ssr:false` (import from `@/components/map`) |
| `src/app/(app)/…` | Authenticated dashboard pages (AppShell guard; drivers redirected to `/driver`) |
| `src/app/driver` | Mobile driver app |

## Screens → endpoints
| Screen | Endpoints |
|---|---|
| Dashboard | `/analytics/summary`, `/shipments?q=&status=`, `/alerts`, WS `/ws/alerts` |
| Shipment | `/shipments/{id}`, `/tracking`, `/track`, `/alerts`, `POST /eta`, `PATCH /legs/{leg_id}`, WS `/ws/shipments/{id}` |
| New shipment | `/companies`, `/devices`, `POST /shipments` (corridor templates in `src/lib/corridors.ts`) |
| Analytics | `/analytics/stop-hotspots`, `/analytics/customs-dwell` |
| Driver | `/driver/assignments`, `watchPosition` → `POST /telemetry`; offline queue (localStorage) → `POST /telemetry/batch`; `/geofences/contains` |
| Admin | `/geofences`, `/devices`, `/companies`, `/users` |

## Conventions
- GeoJSON is `[lon, lat]`; point fields are `latitude`/`longitude`.
- Translate enums in the UI with `te()`, never in the API.
- Charts: series `#257de0`, 2px lines, crosshair tooltip; status colours always paired with an icon/label.
