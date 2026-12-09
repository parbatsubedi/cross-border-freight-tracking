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

## Installation

### 1. Prerequisites
| Tool | Version | Needed for |
|---|---|---|
| Git | any | cloning the repository |
| Docker Engine + Docker Compose v2 | Docker 24+ (`docker compose version`) | running everything (database, Redis, API, web app) |
| Node.js + npm | 20 LTS | *optional*: frontend tests, HTTPS phone testing, running the web app outside Docker |
| Google Chrome | recent | *optional*: browser end-to-end tests |

Hardware: about 4 GB free RAM and 5 GB disk. Free host ports: `3000` (web), `8000` (API),
`5434` (PostgreSQL) and `6379` (Redis); see *Troubleshooting* to change them.
On Windows use Docker Desktop with the WSL 2 backend and run the commands in a WSL terminal.

### 2. Get the code
```bash
git clone git@github.com:parbatsubedi/cross-border-freight-tracking.git
# or: git clone https://github.com/parbatsubedi/cross-border-freight-tracking.git
cd cross-border-freight-tracking
```

### 3. Configure (optional)
Every setting has a working development default. To change any of them:
```bash
cp .env.example .env    # then edit: ports, DB password, SECRET_KEY, DEVICE_INGEST_KEY, ...
```
For anything beyond local use, set a new `SECRET_KEY` (`openssl rand -hex 32`) and `DEVICE_INGEST_KEY`.

### 4. Build and start the stack
```bash
docker compose up -d --build
```
This starts PostGIS, Redis, the FastAPI backend (applies database migrations automatically) and the
Next.js web app. The first start takes a few minutes (image build and `npm install`). Check it:
```bash
docker compose ps                       # all services "running" / "healthy"
curl http://localhost:8000/health       # {"status":"ok", ...}
```

### 5. Load demo data and train the models
```bash
docker compose exec backend python -m scripts.seed_data       # companies, users, geofences, 2 shipments
docker compose exec backend python -m scripts.train_models    # ETA (XGBoost) + Isolation Forest
```
`seed_data` is idempotent (safe to re-run; it also resets the demo shipments). Models are trained
automatically on first use if you skip the second command.

### 6. Open the application
| What | URL |
|---|---|
| Web app (dashboard, live map, analytics, admin) | http://localhost:3000 |
| Driver app (phone layout) | http://localhost:3000/driver |
| API documentation (Swagger) | http://localhost:8000/api/v1/docs |
| ReDoc / OpenAPI JSON | http://localhost:8000/api/v1/redoc · `/api/v1/openapi.json` |

Demo logins (password `Freight@2026` for all):

| Role | Phone number | Notes |
|---|---|---|
| Admin | `+9779800000000` | everything, incl. geofences and companies |
| SME owner (importer) | `+9779800000001` | own company's shipments, users, devices |
| Clearing agent | `+9779800000002` | shipments it clears |
| Driver | `+9779800000003` | shipment `NPL-CN-2026`, device `TEST-PHONE-01` |
| Driver (cold chain) | `+9779800000004` | shipment `NPL-CN-3051`, device `TEST-REEFER-02` |

## Running the project

### Everyday commands
```bash
docker compose up -d                      # start (after the first build)
docker compose stop                       # stop, keep data
docker compose logs -f backend frontend   # follow logs
docker compose down                       # remove containers, keep the database volume
docker compose down -v                    # remove everything incl. data (then repeat steps 4–5)
```
Backend and frontend code are mounted into the containers and reload on save. Rebuild
(`docker compose up -d --build`) only after changing `backend/requirements*.txt` or the `Dockerfile`.

### See tracking in action (simulated trips)
```bash
# Live: a truck drives NPL-CN-2026 from Rasuwagadhi to Kathmandu; open the shipment page to watch it.
docker compose exec backend python -m scripts.simulate_trip live NPL-CN-2026 --speedup 30
# Cold-chain reefer on the Araniko (Tatopani) corridor
docker compose exec backend python -m scripts.simulate_trip live NPL-CN-3051
# Past delivered trips for analytics and ETA training, then retrain with them
docker compose exec backend python -m scripts.simulate_trip history --seed 4
docker compose exec backend python -m scripts.train_models --with-history
```
Re-run `seed_data` to reset the demo shipments afterwards.

### Track with a real phone
Browsers only give GPS to secure pages, so serve the web app over HTTPS from your machine
(needs Node.js 20):
```bash
docker compose stop frontend               # free port 3000
cd frontend && npm install && npm run dev:https
```
Open `https://<your-computer-LAN-IP>:3000` on the phone (same Wi-Fi), accept the development
certificate, sign in as a driver and press **Start tracking**. The seeded **Bhaktapur Test Zone**
(27.6710, 85.4298) behaves like a customs yard, so you can trigger milestones locally.

### Send data from an IoT tracker or script
```bash
curl -X POST http://localhost:8000/api/v1/telemetry \
  -H "X-Device-Key: dev-device-ingest-key" -H "Content-Type: application/json" \
  -d '{"device_identifier":"TEST-PHONE-01","latitude":27.6710,"longitude":85.4298,"recorded_at":"'$(date -u +%FT%TZ)'"}'
```

### Optional: real-road map matching (OSRM)
Needs about 4 GB of extra RAM while preparing the data:
```bash
./scripts/prepare_osrm.sh                         # downloads and clips the Nepal OSM extract
docker compose --profile osrm up -d osrm
docker compose exec backend python -m scripts.seed_data   # planned routes now follow real roads
```
Without OSRM, map matching falls back to the Kalman-filtered positions.

### Run the tests
```bash
docker compose exec backend pytest -q                 # backend: 102 tests (~98 % coverage with --cov)
cd frontend && npm install                            # once, for the two commands below
npm test                                              # frontend unit tests (Vitest)
npm run test:e2e                                      # browser end-to-end tests (stack must be running and seeded)
```

### Run the web app without Docker (optional)
```bash
docker compose up -d db redis backend
cd frontend && cp .env.example .env.local && npm install && npm run dev   # http://localhost:3000
```

## Troubleshooting
| Problem | Fix |
|---|---|
| `port is already allocated` | set `POSTGRES_HOST_PORT`, `REDIS_HOST_PORT` or `FRONTEND_HOST_PORT` in `.env`; API port: edit `8000:8000` in `docker-compose.yml` |
| Web app shows a login loop / API errors | `docker compose logs backend`; make sure `curl localhost:8000/health` is OK |
| Empty dashboard | run `seed_data` (step 5) and sign in as the SME owner |
| ETA missing | run `train_models`, then send a new GPS fix or press *Recompute ETA* |
| Phone says GPS needs a secure page | use the HTTPS instructions above (`localhost` works without HTTPS on the computer itself) |
| Frontend changes not picked up in Docker | `docker compose restart frontend` |
| Start completely fresh | `docker compose down -v && docker compose up -d --build`, then step 5 |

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
