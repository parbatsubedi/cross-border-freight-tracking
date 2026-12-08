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
agent `+9779800000002`, driver `+9779800000003`. Device `TEST-PHONE-01`, shipment `NPL-CN-2026`.
Models are also trained automatically on first use if missing.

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
- OSRM is not part of the stack; map matching falls back to EKF output and sets a 60 s cooldown key `osrm:unavailable`.
