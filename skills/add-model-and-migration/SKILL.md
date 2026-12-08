---
name: add-model-and-migration
description: Add or change SQLAlchemy/GeoAlchemy2 models, enums or spatial columns and generate a clean async Alembic migration. Use for any database schema change.
---

# Add a model or schema change

## Model conventions (`backend/app/models/`)
- One module per aggregate; export every model and enum from `models/__init__.py` (Alembic sees only imported models).
- Primary keys: `uuid_pk()` from `mixins.py` (Python + `gen_random_uuid()` default). High-volume append-only tables use `BigInteger` + `Identity()`.
- Timestamps: inherit `TimestampMixin` (timezone-aware `created_at`/`updated_at`). Tables without it that have
  server defaults must set `__mapper_args__ = {"eager_defaults": True}` so async code never lazy-loads them.
- Enums: add a `str, enum.Enum` to `enums.py` and map with `db_enum(MyEnum, "my_enum")` — VARCHAR + CHECK,
  storing `.value`. Adding a value later = a migration that recreates the CHECK constraint.
- Spatial: `Geometry(geometry_type="POINT|LINESTRING|POLYGON", srid=4326, spatial_index=True|False)`,
  annotated `Mapped[WKBElement]`. Add `spatial_index=True` when the column is used in spatial predicates.
- Foreign keys: always choose `ondelete` explicitly. Relationships default to `lazy="raise"`;
  use `lazy="selectin"` only for small always-needed collections (e.g. `Shipment.legs`).

## Migration
```bash
docker compose exec backend alembic revision --autogenerate -m "short description"
```
1. Open the new file in `backend/alembic/versions/`. Rename the file and set `revision` to the next
   readable id (`0003`, `0004`, ...) and keep `down_revision` pointing at the previous one.
2. Check: spatial tables use `op.create_geospatial_table` / `create_geospatial_index` (GeoAlchemy2 writer);
   nothing touches PostGIS `tiger`/`topology` tables (filtered in `env.py`).
3. Add data migrations / CHECK-constraint changes by hand where autogenerate cannot. Adding an enum
   value means dropping and recreating its CHECK constraint (see `0003_cold_chain_monitoring.py`).
   Wrap already-final names in `op.f("ck_table_name")` for `drop_constraint`, otherwise the naming
   convention is applied twice; `create_check_constraint("short_name", ...)` gets the convention applied.
4. Verify round trip and drift:
```bash
docker compose exec backend sh -c "alembic upgrade head && alembic downgrade -1 && alembic upgrade head && alembic check"
```

## Then
- Add/extend Pydantic schemas in `backend/app/schemas/` (geometry via `schemas/geo.py` types: `GeoPoint`,
  `GeoJSONPolygon`, `GeoJSONLineString` for input; `PointOut`, `PolygonOut`, `LineStringOut` for output).
- Update `scripts/seed_data.py` if demo data should include the new entity (keep it idempotent via `upsert`).
- Add tests; run `pytest -q`.
