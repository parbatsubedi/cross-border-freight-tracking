---
name: run-and-test
description: Start the Docker stack, seed demo data, train ML models, run the pytest suite and smoke-test the API. Use before and after any change.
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
```bash
docker compose exec backend python -m scripts.simulate_trip live NPL-CN-2026 --speedup 30   # live, watch the map
docker compose exec backend python -m scripts.simulate_trip live NPL-CN-3051                 # cold-chain reefer, Araniko corridor
docker compose exec backend python -m scripts.simulate_trip history --seed 4                 # past delivered trip (analytics/ETA history)
docker compose exec backend python -m scripts.train_models --with-history
```
Live mode posts through `/api/v1/telemetry` with `X-Device-Key`, so WebSocket clients see it.
Re-run `seed_data` to reset NPL-CN-2026 / NPL-CN-3051 afterwards.

## Optional OSRM
`./scripts/prepare_osrm.sh` (downloads/clips OSM data), then `docker compose --profile osrm up -d osrm`
and re-seed so planned routes follow real roads. Without it, map matching falls back to the EKF output.

## Tests
```bash
docker compose exec backend pytest -q                 # all
docker compose exec backend pytest -q tests/test_api.py -k flow
```
- Tests use the real PostGIS/Redis. The `session` fixture wraps each test in a rolled-back
  transaction (`join_transaction_mode="create_savepoint"`, so endpoint `commit()` is safe);
  the `redis` fixture uses DB 15 and is flushed afterwards.
- `corridor_shipment` fixture: shipment on the Pasang Lhamu corridor with its own customs yard
  (Dhunche, 28.1110/85.2970) and destination (Betrawati, 27.9690/85.1850) geofences.
- API tests: override `get_db`/`get_redis` on `app.main.api_v1` (the mounted sub-app), not `app`.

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
