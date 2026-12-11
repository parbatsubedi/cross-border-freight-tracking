---
name: run-and-test
description: Start the Docker stack, seed demo data, train ML models, run the backend (pytest), frontend unit (Vitest) and end-to-end (Playwright) test suites, and smoke-test the API. Use before and after any change.
---

# Run and test

## Start
```bash
docker compose up -d --build        # db, redis, backend; backend runs `alembic upgrade head` then uvicorn --reload
curl -s localhost:8000/health       # {"status":"ok", ...} with PostGIS + Redis versions
```
Code under `backend/` is bind-mounted; uvicorn reloads on save. Rebuild only after editing
`requirements*.txt` or the `Dockerfile`.

## Data and models
```bash
docker compose exec backend python -m scripts.seed_data      # idempotent; also clears tracking state in Redis
docker compose exec backend python -m scripts.train_models   # writes backend/ml_models/* (git-ignored)
```
Seed logins (password `Freight@2026`): admin `+9779800000000`, SME owner `+9779800000001`,
agent `+9779800000002`, drivers `+9779800000003` (NPL-CN-2026, device `TEST-PHONE-01`) and
`+9779800000004` (cold-chain NPL-CN-3051, device `TEST-REEFER-02`).
Models are also trained automatically on first use if missing.

## Simulate trips (demo data)
Engine: `backend/app/services/demo_simulator.py`, used by the admin API `/api/v1/demo/*` (web app:
*Administration → Demo simulator* and a card on each shipment page) and by the CLI:
```bash
docker compose exec backend python -m scripts.simulate_trip live NPL-CN-2026 --minutes 5      # live, watch the map
docker compose exec backend python -m scripts.simulate_trip live NPL-CN-3051 --minutes 5      # cold-chain reefer, Araniko corridor
docker compose exec backend python -m scripts.simulate_trip history --seed 4                  # past delivered trip (analytics/ETA history)
docker compose exec backend python -m scripts.train_models --with-history
```
- Fixes go straight into `TrackingPipeline` (not over HTTP) and are published to Redis, so WebSocket clients see them.
- Simulated clock: timestamps run `speedup`x faster than real time, start in the past and reach "now" at
  arrival (`timestamps()`); fixes may never be in the future. Stops use dense fixes first (`SETTLE_*`) so
  the EKF speed settles and long-stop detection works, then 540 s steps (EKF re-initialises after 600 s gaps).
- `prepare_live` restarts the last leg with a device: deletes its telemetry and the shipment's alerts outside
  earlier legs, clears the Redis tracking state, status back to `IN_TRANSIT`.
- Runs live in an in-process registry (lost on backend reload). Tests inject a no-op `sleep` and a session
  factory yielding the test session (`tests/test_demo_simulator.py`).
- Re-run `seed_data` to reset NPL-CN-2026 / NPL-CN-3051 completely.

## Optional OSRM
`./scripts/prepare_osrm.sh` (downloads/clips OSM data), then `docker compose --profile osrm up -d osrm`
and re-seed so planned routes follow real roads. Without it, map matching falls back to the EKF output.

## Tests
Three layers; all must pass before committing.

```bash
docker compose exec backend pytest -q                         # backend: algorithms + every API endpoint
docker compose exec backend pytest -q --cov                   # with coverage (target: stays >= 95 %)
docker compose exec backend pytest -q tests/test_api_shipments.py -k eta
cd frontend && npm test                                       # Vitest: lib + component unit tests (jsdom)
cd frontend && npm run test:e2e                               # Playwright: real browser vs the running stack
```

### Backend (pytest) layout
| File | Covers |
|---|---|
| `test_kalman_filter.py`, `test_geodesy_*`, `test_geofence_service.py`, `test_eta_predictor.py`, `test_anomaly_detector.py`, `test_cold_chain.py`, `test_map_matcher.py`, `test_analytics.py` | algorithms (thesis chapters) |
| `test_api.py` | main tracking flow, scoping, analytics |
| `test_api_auth_users.py` | login, tokens, profile, user management permissions |
| `test_api_shipments.py` | listing/search, create rules, updates, legs, tracking, track, ETA |
| `test_api_telemetry.py` | ingestion validation, caller rules, offline batch, delivery, live publish |
| `test_api_admin.py` | health, geofences, companies, devices, alert feed |
| `test_ws.py` | WebSocket relays |
| `test_demo_simulator.py` | trip planning, simulated clock, live replay, `/demo` API |

- Shared fixtures in `conftest.py`: `session`, `redis`, `client` (httpx against `/api/v1`), `corridor_shipment`
  and `world` (owner, driver, outsider, agent, admin, device, active leg 2). Helpers in `tests/support.py`:
  `token(client, user)`, `fix(device, lat, lon, at, **extra)`, `minutes_ago(n)`, points `DHUNCHE_YARD`,
  `TEST_DESTINATION`, `OUTSIDE`.
- A 409 from `commit_or_conflict` rolls back the shared test session and expires `world` objects: read ids
  you still need (e.g. `world["device"].device_id`) *before* the request that conflicts.
- Tests that hit the app's global `engine`/`redis_client` (e.g. `/health`) must dispose them afterwards, or
  later WebSocket tests fail with "Event loop is closed".
- Coverage needs `concurrency = greenlet` (set in `.coveragerc`), otherwise async ORM code looks uncovered.
- Tests use the real PostGIS/Redis. The `session` fixture wraps each test in a rolled-back
  transaction (`join_transaction_mode="create_savepoint"`, so endpoint `commit()` is safe);
  the `redis` fixture uses DB 15 and is flushed afterwards.
- `corridor_shipment` fixture: shipment on the Pasang Lhamu corridor with its own customs yard
  (Dhunche, 28.1110/85.2970) and destination (Betrawati, 27.9690/85.1850) geofences.
- API tests: override `get_db`/`get_redis` on `app.main.api_v1` (the mounted sub-app), not `app`.

### Frontend
- Unit tests live next to the code (`src/**/*.test.ts(x)`); `src/test/setup.ts` adds jest-dom matchers.
  `i18n.test.tsx` checks every backend enum (read from `schema.d.ts`) is translated in en/ne/zh — run
  `npm run gen:api` first after adding an enum value.
- E2E specs in `frontend/e2e/` use the system Google Chrome (`E2E_CHANNEL`), stub map tiles, and fail on any
  console error. They create their own `TST-EE-…` shipments and users via `AdminApi` (demo admin login),
  so the demo data is untouched. `driver.spec.ts` runs on a phone viewport and drives GPS through a
  `watchPosition` stub (headless Chrome ignores emulated location changes for existing watchers).

## Smoke test (live server)
```bash
B=localhost:8000/api/v1
TOK=$(curl -s $B/auth/login -H 'content-type: application/json' \
  -d '{"phone_number":"+9779800000003","password":"Freight@2026"}' | python3 -c "import sys,json;print(json.load(sys.stdin)['access_token'])")
curl -s $B/telemetry -H "authorization: Bearer $TOK" -H 'content-type: application/json' \
  -d "{\"device_identifier\":\"TEST-PHONE-01\",\"latitude\":27.6710,\"longitude\":85.4298,\"recorded_at\":\"$(date -u +%FT%TZ)\"}"
```
Swagger UI: http://localhost:8000/api/v1/docs

## Gotchas
- Host port 5432/5433 are taken by other local stacks; Postgres is published on `5434`.
- OSRM is an optional compose profile; when it is down, map matching falls back to EKF output and sets a 60 s cooldown key `osrm:unavailable`.
