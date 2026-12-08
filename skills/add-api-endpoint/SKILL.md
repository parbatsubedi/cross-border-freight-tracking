---
name: add-api-endpoint
description: Add or modify a frontend-facing REST endpoint under /api/v1 with full Swagger documentation, auth, row-level scope and tests.
---

# Add an API endpoint

The frontend API is a separate FastAPI app mounted at `/api/v1` (`app/main.py` → `api_v1`).
Its Swagger UI (`/api/v1/docs`) is the contract the Next.js frontend is built against.

## Steps
1. **Router**: add to the matching module in `backend/app/api/v1/` or create a new one with
   `router = APIRouter(prefix="/thing", tags=["Things"], responses=AUTH_ERRORS)` and register it in
   `api/v1/__init__.py`. For a new tag, add its description to `TAGS` in `api/v1/openapi.py`
   (and a row to the "Typical frontend flows" table if it is a new screen).
2. **Schemas**: request/response models in `backend/app/schemas/` with `Field(..., examples=[...])`
   for realistic Swagger examples (Nepal/China corridor data). Read models subclass `ORMModel`.
   Lists return `Page[T]` with `limit`/`offset`.
3. **Decorator**: always set `response_model`, `summary`, `description` (say which screen uses it),
   `status_code` for creates (201) / deletes (204), and `responses=` for each non-2xx case
   (`NOT_FOUND`, `{409: ...}`, ...).
4. **Auth**: `user: CurrentUser` for any logged-in user; `dependencies=[Depends(require_roles(UserRole.ADMIN, ...))]`
   for role checks. Shipment-related data must be filtered with `repositories.shipments.scope_clause(user)`
   or fetched via `get_scoped(...)` — return 404 (not 403) for rows outside the caller's scope.
5. **DB**: use `DbSession` / `RedisClient` from `api/deps.py`. Writes end with
   `await commit_or_conflict(db, "human readable reason")` to turn integrity errors into 409.
   Convert geometry inputs with `.to_wkb()`; outputs convert automatically via `PointOut`/`PolygonOut`.
   Put queries reused elsewhere in `backend/app/repositories/`.
6. **Tests**: add to `backend/tests/test_api.py` (fixtures `client`, `world`); cover success, auth/role
   failure, scope (another company gets 404) and validation (422).
7. Verify: `pytest -q`, then open `/api/v1/docs` and check the endpoint renders with examples.
