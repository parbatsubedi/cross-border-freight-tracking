# Cross-Border Smart Freight Tracking & Visibility Platform

End-to-end cargo visibility for Nepalese SME importers and exporters on the Nepal–China corridor:
Chinese supplier hubs → Rasuwagadhi (Kerung) / Tatopani dry ports → Nepal Customs → Kathmandu.
Master's project, Tribhuvan University (Bhaktapur Multiple Campus).

**Using the app:** see the [user manual](docs/USER_MANUAL.md) (every menu and feature, with screenshots, plus a demo script).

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
- **Demo simulator**: virtual trucks with scripted events (customs hold, landslide, detour, door opening, reefer excursion) for demonstrations without GPS hardware.
- **REST API** with role-based access (admin, SME owner, clearing agent, driver) and Swagger docs.

## Installation

There are two ways to install and run the project. Pick one:

| | Option A: Docker (recommended) | Option B: manual |
|---|---|---|
| What you install | Docker only | Python, PostgreSQL + PostGIS, Redis, Node.js |
| Start command | one `docker compose up` | backend server and frontend server in two terminals |
| Best for | quick setup, demos, same environment everywhere | machines without Docker, debugging, IDE breakpoints |

Steps 1 to 3 are the same for both options.

### 1. Prerequisites
| Tool | Version | Option A (Docker) | Option B (manual) |
|---|---|---|---|
| Git | any | required | required |
| Docker Engine + Docker Compose v2 | Docker 24+ (`docker compose version`) | required | not needed |
| Python | 3.11 (3.12 also works) | not needed | required |
| PostgreSQL + PostGIS | PostgreSQL 16, PostGIS 3.4 | not needed (container) | required |
| Redis | 7 | not needed (container) | required |
| Node.js + npm | 20 LTS | *optional*: frontend tests, HTTPS phone testing | required |
| Google Chrome | recent | *optional*: browser end-to-end tests | *optional*: browser end-to-end tests |

Hardware: about 4 GB free RAM and 5 GB disk. Free host ports: `3000` (web), `8000` (API),
`5434` (PostgreSQL) and `6379` (Redis); see *Troubleshooting* to change them.
Windows 10/11 works with both options. Option A uses Docker Desktop. For Option B, see
[B-Win](#b-win-manual-setup-on-windows-powershell). In PowerShell, type the commands below as shown,
except for the Windows-specific ones that are marked.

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
# Windows PowerShell: Copy-Item .env.example .env
```
For anything beyond local use, set a new `SECRET_KEY` (`openssl rand -hex 32`) and `DEVICE_INGEST_KEY`.

### 4. Option A: install and run with Docker

#### A0. Windows only: install Docker Desktop
1. Install **Docker Desktop** (https://www.docker.com/products/docker-desktop/) or run
   `winget install Docker.DockerDesktop`. Keep "Use WSL 2 instead of Hyper-V" ticked and reboot when asked.
2. Start Docker Desktop and wait until it shows *Engine running*.
3. Install Git (`winget install Git.Git`). Open **PowerShell** in the folder where you want the project
   and run steps 2 and 3 above. `.gitattributes` keeps Linux line endings for the container files.
4. Run steps A1 and A2 below in the same PowerShell window. The `docker compose ...` commands are
   the same on Windows. In Docker Desktop, open *Settings → Resources* and give it at least 4 GB of memory.

#### A1. Build and start the stack
```bash
docker compose up -d --build
```
This starts PostGIS, Redis, the FastAPI backend (applies database migrations automatically) and the
Next.js web app. The first start takes a few minutes (image build and `npm install`). Check it:
```bash
docker compose ps                       # all services "running" / "healthy"
curl http://localhost:8000/health       # {"status":"ok", ...}
```

#### A2. Load demo data and train the models
```bash
docker compose exec backend python -m scripts.seed_data       # companies, users, geofences, 2 shipments
docker compose exec backend python -m scripts.train_models    # ETA (XGBoost) + Isolation Forest
```
`seed_data` is idempotent (safe to re-run; it also resets the demo shipments). Models are trained
automatically on first use if you skip the second command.

To stop: `docker compose stop`. Continue with [step 6](#6-open-the-application).

### 5. Option B: install and run manually (without Docker)

You run four things yourself: PostgreSQL with PostGIS, Redis, the **backend server** (FastAPI on
port 8000) and the **frontend server** (Next.js on port 3000). Steps B1 to B5 are for Linux
(Ubuntu/Debian) and macOS. **On Windows, follow [B-Win](#b-win-manual-setup-on-windows-powershell)**
(or run B1 to B5 as written in a WSL 2 Ubuntu terminal).

#### B1. Install the system packages
```bash
# Ubuntu / Debian (PostgreSQL 16 needs the PGDG apt repo on Ubuntu < 24.04: https://www.postgresql.org/download/linux/ubuntu/)
sudo apt update
sudo apt install -y git python3.11 python3.11-venv python3-pip libgomp1 \
                    postgresql-16 postgresql-16-postgis-3 redis-server
curl -fsSL https://deb.nodesource.com/setup_20.x | sudo -E bash - && sudo apt install -y nodejs
sudo systemctl enable --now postgresql redis-server

# macOS (Homebrew)
brew install python@3.11 postgresql@16 postgis redis node@20 libomp
brew services start postgresql@16 && brew services start redis
```
Check them: `psql --version`, `redis-cli ping` (prints `PONG`), `python3.11 --version`, `node --version`.

#### B2. Create the database
```bash
sudo -u postgres psql <<'SQL'
CREATE USER freight WITH PASSWORD 'freight_secret';
CREATE DATABASE freight_db OWNER freight;
\c freight_db
CREATE EXTENSION IF NOT EXISTS postgis;
SQL
```
On macOS run `psql postgres` instead of `sudo -u postgres psql`. PostGIS must be enabled by a
superuser, as above. The migrations create everything else.

#### B3. Backend server (terminal 1)
```bash
cd backend
python3.11 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements-dev.txt       # app + test dependencies

# Point the backend at your local services (this file is git-ignored)
cat > .env <<'ENV'
POSTGRES_HOST=localhost
POSTGRES_PORT=5432
POSTGRES_USER=freight
POSTGRES_PASSWORD=freight_secret
POSTGRES_DB=freight_db
REDIS_URL=redis://localhost:6379/0
SECRET_KEY=change-me-in-production-use-openssl-rand-hex-32
DEVICE_INGEST_KEY=dev-device-ingest-key
CORS_ORIGINS=http://localhost:3000,http://127.0.0.1:3000
ENV

alembic upgrade head                      # create the tables
python -m scripts.seed_data               # demo companies, users, geofences, shipments
python -m scripts.train_models            # ETA (XGBoost) + Isolation Forest models
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```
Check it: `curl http://localhost:8000/health` should print `{"status":"ok", ...}`. Swagger is at
http://localhost:8000/api/v1/docs. Next time you only need
`cd backend && source .venv/bin/activate && uvicorn app.main:app --reload --port 8000`.

#### B4. Frontend server (terminal 2)
```bash
cd frontend
cp .env.example .env.local                # BACKEND_URL=http://localhost:8000
npm install
npm run dev                               # development server with hot reload: http://localhost:3000
```
For a production build instead of the dev server: `npm run build && npm start`.

#### B5. Everyday commands without Docker
| Task | Command (backend ones inside `backend/` with the venv active) |
|---|---|
| Run backend tests | `pytest -q` (uses your local DB with rolled-back transactions, and Redis DB 15) |
| New migration after a model change | `alembic revision --autogenerate -m "..."` then `alembic upgrade head` |
| Simulate a live trip | `python -m scripts.simulate_trip live NPL-CN-2026 --minutes 5` |
| Reproduce the report's evaluation | `python -m scripts.evaluate` (writes `ml_models/evaluation/`) |
| Frontend tests | `cd frontend && npm test` and `npm run test:e2e` |
| Regenerate API types | `cd frontend && npm run gen:api` (backend must be running) |

Wherever this README shows `docker compose exec backend <command>`, run `<command>` from
`backend/` with the venv active instead.

#### B-Win. Manual setup on Windows (PowerShell)
Use Windows 10/11 and **PowerShell** (not `cmd`). Commands marked *admin* need
*Run as administrator*.

**1. Install the tools** (*admin*; or download the installers from the sites shown):
```powershell
winget install Git.Git
winget install Python.Python.3.11            # python.org: tick "Add python.exe to PATH"
winget install OpenJS.NodeJS.LTS             # nodejs.org, version 20 or newer
winget install PostgreSQL.PostgreSQL.16      # enterprisedb.com: remember the 'postgres' password you set
```
- **PostGIS:** open *Start → PostgreSQL 16 → Application Stack Builder*. Choose your PostgreSQL 16
  server, then *Spatial Extensions → PostGIS 3.4 Bundle*, and finish the wizard.
- **Redis:** Redis has no official Windows build. Use one of these:
  - Memurai, a Redis-compatible Windows service: `winget install Memurai.MemuraiDeveloper` (or memurai.com).
  - Docker, if you have it: `docker run -d --name freight-redis -p 6379:6379 --restart unless-stopped redis:7-alpine`.
  - Inside WSL: `sudo apt install redis-server` (WSL forwards `localhost:6379` to Windows).

Close and reopen PowerShell so the new `PATH` applies. Then check the versions:
`python --version`, `node --version`, `git --version`. Allow venv activation scripts once:
```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

**2. Get the code and create the database:**
```powershell
git clone https://github.com/parbatsubedi/cross-border-freight-tracking.git
cd cross-border-freight-tracking
$env:Path += ";C:\Program Files\PostgreSQL\16\bin"     # psql for this window
@'
CREATE USER freight WITH PASSWORD 'freight_secret';
CREATE DATABASE freight_db OWNER freight;
\c freight_db
CREATE EXTENSION IF NOT EXISTS postgis;
'@ | psql -U postgres                                   # asks for the postgres password from the installer
```

**3. Backend server (PowerShell window 1):**
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1                            # prompt now starts with (.venv)
python -m pip install --upgrade pip
pip install -r requirements-dev.txt

# ASCII encoding matters: a UTF-8 byte-order mark would break the first setting
@'
POSTGRES_HOST=localhost
POSTGRES_PORT=5432
POSTGRES_USER=freight
POSTGRES_PASSWORD=freight_secret
POSTGRES_DB=freight_db
REDIS_URL=redis://localhost:6379/0
SECRET_KEY=change-me-in-production-use-openssl-rand-hex-32
DEVICE_INGEST_KEY=dev-device-ingest-key
CORS_ORIGINS=http://localhost:3000,http://127.0.0.1:3000
'@ | Set-Content -Encoding ascii .env

alembic upgrade head
python -m scripts.seed_data
python -m scripts.train_models
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```
Check it in a browser: http://localhost:8000/health and http://localhost:8000/api/v1/docs.
To start it again later: `cd backend; .\.venv\Scripts\Activate.ps1; uvicorn app.main:app --reload --port 8000`.

**4. Frontend server (PowerShell window 2):**
```powershell
cd cross-border-freight-tracking\frontend
Copy-Item .env.example .env.local
npm install
npm run dev                                             # http://localhost:3000
```

**5. Tests and other commands** are the same as in B5, run in the activated venv
(`pytest -q`, `python -m scripts.simulate_trip live NPL-CN-2026 --minutes 5`, `npm test`, ...).

**Windows troubleshooting**
| Problem | Fix |
|---|---|
| `Activate.ps1 cannot be loaded because running scripts is disabled` | `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` |
| `python` opens the Microsoft Store | *Settings → Apps → Advanced app settings → App execution aliases*: turn off the `python.exe` aliases, then reopen PowerShell |
| `'psql' is not recognized` | add `C:\Program Files\PostgreSQL\16\bin` to `PATH` (see step 2) |
| `extension "postgis" is not available` | install the PostGIS bundle with Stack Builder (step 1) |
| `Error 10061 connecting to localhost:6379` | Redis/Memurai is not running: `Start-Service Memurai`, or start the Redis container |
| XGBoost DLL load failed | install the *Microsoft Visual C++ Redistributable* (`winget install Microsoft.VCRedist.2015+.x64`) |
| Windows Firewall prompt for Python / Node | allow on *Private* networks (needed only for phone testing on Wi-Fi) |
| Docker: `exec /bin/sh^M` or `\r` errors | the files were checked out with Windows line endings: `git config --global core.autocrlf input`, then clone again |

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

### See tracking in action without a GPS tracker (demo simulator)
No hardware needed. A virtual truck drives a shipment's planned route and its GPS fixes go through
the real pipeline (EKF, map matching, geofences, anomaly detection, cold chain, ETA) and the live
WebSocket, so every screen reacts as it would to a real device.

**In the web app (best for a live demo):** log in as the admin (`+9779800000000`), open
*Administration → Demo simulator*, click **Open and simulate** next to `NPL-CN-2026` and press
**Start simulated trip**. Pick how many real minutes the trip should take (2 to 20) and which events
happen on the way: customs hold, landslide stop (long-stop alert), detour (route-deviation alert),
container door opened (tamper alert), reefer warming up (temperature alert, cold-chain shipments),
GPS noise spikes. The same page generates delivered **past trips** that fill the Analytics page.

**From the command line** (same engine):
```bash
docker compose exec backend python -m scripts.simulate_trip live NPL-CN-2026 --minutes 5
docker compose exec backend python -m scripts.simulate_trip live NPL-CN-3051 --minutes 5 --landslide-hours 3   # cold chain
docker compose exec backend python -m scripts.simulate_trip history --seed 4        # a delivered past trip
docker compose exec backend python -m scripts.train_models --with-history           # retrain ETA with them
```
Starting a live trip restarts that shipment's tracking from the origin. Fix timestamps follow a fast
simulated clock that catches up with real time on arrival, so early in a run the page shows
"last update: N hours ago". Re-run `seed_data` to reset the demo shipments completely. Set
`DEMO_SIMULATOR_ENABLED=false` to switch the simulator API off (e.g. in production).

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
docker compose exec backend pytest -q                 # backend: 105 tests (~98 % coverage with --cov)
cd frontend && npm install                            # once, for the two commands below
npm test                                              # frontend unit tests (Vitest)
npm run test:e2e                                      # browser end-to-end tests (stack must be running and seeded)
```

### Mixed setup: backend in Docker, web app on the host
```bash
docker compose up -d db redis backend
cd frontend && cp .env.example .env.local && npm install && npm run dev   # http://localhost:3000
```
For a fully manual setup, see [Option B](#5-option-b-install-and-run-manually-without-docker).

## Troubleshooting
| Problem | Fix |
|---|---|
| `port is already allocated` | set `POSTGRES_HOST_PORT`, `REDIS_HOST_PORT` or `FRONTEND_HOST_PORT` in `.env`; API port: edit `8000:8000` in `docker-compose.yml` |
| Web app shows a login loop / API errors | `docker compose logs backend`; make sure `curl localhost:8000/health` is OK |
| Empty dashboard | run `seed_data` (step A2 / B3) and sign in as the SME owner |
| ETA missing | run `train_models`, then send a new GPS fix or press *Recompute ETA* |
| Phone says GPS needs a secure page | use the HTTPS instructions above (`localhost` works without HTTPS on the computer itself) |
| Frontend changes not picked up in Docker | `docker compose restart frontend` |
| Start completely fresh | `docker compose down -v && docker compose up -d --build`, then step A2 |
| Manual: `permission denied to create extension "postgis"` | run `CREATE EXTENSION postgis;` in `freight_db` as the `postgres` superuser (step B2) |
| Manual: `connection refused` on 5432 / 6379 | start the services: `sudo systemctl start postgresql redis-server` (macOS: `brew services start ...`) |
| Manual: `libgomp.so.1` / `libomp` not found (XGBoost) | `sudo apt install libgomp1` (macOS: `brew install libomp`) |
| Manual: port 3000 / 8000 in use | `uvicorn ... --port 8010` and set `BACKEND_URL=http://localhost:8010` in `frontend/.env.local`; `npm run dev -- -p 3001` |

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
report/                seminar report in LaTeX (Overleaf-ready, see report/README.md)
skills/                task playbooks for contributors and AI agents
AGENTS.md              conventions and rules for agents/contributors
```
