# AGENTS.md

Guidance for AI coding agents (and humans) working on this repository.

## Project

**Cross-Border Smart Freight Tracking & Visibility Platform** for Nepalese SME importers/exporters
(Tribhuvan University Master's project, Bhaktapur Multiple Campus). It tracks cargo on the
Nepal–China corridor: Chinese hubs → Rasuwagadhi (Kerung) / Tatopani dry ports → Nepal Customs →
Kathmandu (Chobhar Dry Port).

Algorithms (each maps to a thesis chapter, keep them documented and tested):

| Module | Algorithm | File |
|---|---|---|
| GPS denoising | Extended Kalman Filter | `backend/app/services/algorithms/kalman_filter.py` |
| Road alignment | HMM map matching (OSRM `/match`) | `.../map_matcher.py` |
| Milestones | PostGIS `ST_Within` (ray casting) + Redis transitions | `.../geofence_service.py` |
| Distances | Haversine, Vincenty, `ST_DistanceSphere` | `.../geodesy.py` |
| ETA | XGBoost regressor (synthetic corridor data) | `.../eta_predictor.py` |
| Security | Rules + Isolation Forest | `.../anomaly_detector.py` |
| Cold chain | Excursion detection with hysteresis | `.../cold_chain.py` |
| Bottlenecks | DBSCAN stop hotspots (haversine) | `.../stop_clustering.py` |

`backend/app/services/tracking_pipeline.py` chains them for every telemetry fix.
`backend/app/services/demo_simulator.py` drives virtual trucks through that pipeline for demos without GPS
hardware (admin API `/api/v1/demo/*`, web *Demo simulator* page, `scripts/simulate_trip.py`).

## Stack & layout

- Docker Compose: `db` (postgis/postgis:16-3.4), `redis` (7-alpine), `backend` (Python 3.11, FastAPI, hot reload).
- `backend/app/core` config (pydantic-settings), async DB engine/session, Redis client, security (JWT, bcrypt).
- `backend/app/models` SQLAlchemy 2.0 + GeoAlchemy2 models (SRID 4326). `enums.py` holds all enums.
- `backend/app/schemas` Pydantic v2 request/response models; `geo.py` converts WKB ⇄ GeoJSON/lat-lon.
- `backend/app/repositories` reusable queries, incl. `scope_clause(user)` for row-level access.
- `backend/app/api/v1` frontend REST API, mounted as its own app at `/api/v1` (Swagger: `/api/v1/docs`).
- `backend/app/ws` WebSocket live tracking: relays Redis `shipment:{id}:live` pub/sub to browsers (`/api/v1/ws/...`, JWT via `?token=`).
- `backend/alembic` async migrations (GeoAlchemy2 helpers). `backend/scripts` seed / training / utilities.
- `backend/tests` pytest against the real PostGIS + Redis (transaction rolled back, Redis DB 15).
- `frontend/` Next.js 15 app (dashboard, admin, driver web app); typed client generated from OpenAPI. See `skills/frontend-integration`.

## Commands (run from repo root)

```bash
docker compose up -d --build                                   # start stack (migrations run automatically)
docker compose exec backend python -m scripts.seed_data        # idempotent demo data
docker compose exec backend python -m scripts.train_models     # XGBoost ETA + Isolation Forest artifacts
docker compose exec backend python -m scripts.train_models --with-history   # + delivered trips from the DB
docker compose exec backend pytest -q                          # full test suite (must stay green)
cd frontend && npm run typecheck && npm test && npm run build  # frontend checks (must pass)
cd frontend && npm run test:e2e                                # browser end-to-end tests vs the running stack
cd frontend && npm run gen:api                                 # regenerate API types after backend changes
docker compose exec backend alembic revision --autogenerate -m "..."   # new migration
docker compose exec backend alembic upgrade head
```

Ports: web `3000`, API `8000`, Postgres on host `5434` (5432/5433 are used by other local stacks), Redis `6379`.

## Rules

1. Read the matching skill in [`skills/`](skills/README.md) before starting a task of that kind.
2. Async everywhere: `AsyncSession`, `redis.asyncio`. Never trigger lazy loads in async code —
   use `selectinload`, `lazy="selectin"`, or `await obj.awaitable_attrs.<rel>`.
3. Geometry is always WGS84 (`srid=4326`); PostGIS point order is `(lon, lat)`; API points use `latitude`/`longitude`.
4. Every schema change ships with an Alembic migration that round-trips (`upgrade` → `downgrade` → `upgrade`) and leaves `alembic check` clean.
5. Every endpoint has `summary`, `description`, `response_model` and documented error responses — the Swagger page is the frontend contract.
6. Every feature ships with tests at the right layer (pytest for backend, Vitest for frontend logic/components,
   Playwright for user flows); `pytest -q`, `npm test` and `npm run test:e2e` must pass before committing.
7. One commit per feature, imperative subject line. **Never commit** AI-assistant/tooling files or attribution:
   no AI-tool directories or instruction files, and no "Co-Authored-By"/"Generated with" lines naming an AI tool or vendor.
   `AGENTS.md` and `skills/` are the only agent-guidance files that belong in the repo.
8. Never commit secrets, `.env`, generated ML artifacts (`backend/ml_models/*.json|*.joblib`) or `docs/*.pdf`.
