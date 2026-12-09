# Cross-Border Smart Freight Tracking & Visibility Platform

End-to-end cargo visibility for Nepalese SME importers and exporters on the Nepal–China corridor:
Chinese supplier hubs → Rasuwagadhi (Kerung) / Tatopani dry ports → Nepal Customs → Kathmandu.
Master's project, Tribhuvan University (Bhaktapur Multiple Campus).

## Features
- **Telemetry ingestion** from clip-on IoT GPS trackers and a driver mobile web app, including offline batch sync.
- **Extended Kalman Filter** denoising of multipath spikes and altitude jitter in Himalayan gorges.
- **HMM map matching** (OSRM) onto the Pasang Lhamu / Araniko highways, with graceful fallback.
- **PostGIS geofencing** of dry ports, customs yards and destinations → milestone alerts and automatic status (`IN_TRANSIT` → `AT_CUSTOMS` → `DELIVERED`).
- **XGBoost ETA** that accounts for customs hold, monsoon, gradient and speed (MAE ≈ 113 min vs ≈ 244 min for distance/speed on the synthetic hold-out set).
- **Anomaly detection**: unscheduled stops > 2 h, deviation > 500 m from the corridor, container-door tamper, plus an Isolation Forest behavioural score.
- **Cold-chain monitoring** (premium add-on): temperature/humidity excursion alerts for reefer containers.
- **Analytics**: DBSCAN stop hotspots and customs dwell statistics for the bottleneck study.
- **Live updates** over WebSockets.
- **REST API** with role-based access (admin, SME owner, clearing agent, driver) and Swagger docs.

## Quick start
```bash
docker compose up -d --build
docker compose exec backend python -m scripts.seed_data
docker compose exec backend python -m scripts.train_models   # optional; trained on first use otherwise
docker compose exec backend pytest -q          # backend tests (102, ~98 % coverage)
cd frontend && npm test && npm run test:e2e    # frontend unit tests + browser end-to-end tests
```
- Web app: http://localhost:3000 (dashboard, shipment live map, analytics, admin; drivers get the
  mobile tracking app at `/driver`; phone GPS needs HTTPS: `cd frontend && npm run dev:https`)
- Frontend API docs (Swagger): http://localhost:8000/api/v1/docs — ReDoc: `/api/v1/redoc`, OpenAPI: `/api/v1/openapi.json`
- Health: http://localhost:8000/health
- Demo logins (password `Freight@2026`): admin `+9779800000000`, SME owner `+9779800000001`,
  clearing agent `+9779800000002`, driver `+9779800000003`; device `TEST-PHONE-01`; shipment `NPL-CN-2026`.
- Local phone testing: the seeded **Bhaktapur Test Zone** (27.6710, 85.4298) behaves as a customs yard.
- Demo trips: `docker compose exec backend python -m scripts.simulate_trip live NPL-CN-2026 --speedup 30`
  (live on the map) or `... simulate_trip history` (a past delivered trip for analytics and ETA training).
- Optional real-road map matching: `./scripts/prepare_osrm.sh` then `docker compose --profile osrm up -d osrm`.

Configuration: copy `.env.example` to `.env` to override defaults (DB credentials, `SECRET_KEY`,
`DEVICE_INGEST_KEY`, `OSRM_BASE_URL`, CORS origins, anomaly thresholds).

## Repository layout
```
backend/
  app/
    api/v1/            REST endpoints (mounted at /api/v1)
    core/              settings, DB/Redis, security
    models/            SQLAlchemy + GeoAlchemy2 models (WGS84)
    schemas/           Pydantic v2 schemas (GeoJSON geometry)
    repositories/      shared queries and access scope
    services/
      algorithms/      EKF, map matching, geofencing, geodesy, ETA, anomaly detection
      tracking_pipeline.py
    ws/                WebSocket live tracking (Redis pub/sub relay)
  alembic/             async migrations
  scripts/             seed, model training, utilities
  tests/               pytest (real PostGIS + Redis)
frontend/              Next.js dashboard + driver web app (http://localhost:3000)
skills/                task playbooks for contributors and AI agents
AGENTS.md              conventions and rules for agents/contributors
```
