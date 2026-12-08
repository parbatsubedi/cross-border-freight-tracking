---
name: add-algorithm
description: Add or tune a tracking algorithm (EKF, map matching, geofencing, ETA model, anomaly detection) or change the telemetry pipeline, with thesis-quality documentation and quantitative tests.
---

# Add or tune an algorithm

## Conventions (`backend/app/services/algorithms/`)
- Module docstring explains the problem on the Nepal–China corridor, the model/equations, and
  robustness measures — it is reused in the thesis. Cite the source paper where applicable.
- Split a **pure core** (numpy/sklearn, no I/O, unit-testable — e.g. `ExtendedKalmanFilter`,
  `point_in_polygon`, `generate_synthetic_dataset`) from an **async service** that loads/saves
  state (Redis) or queries PostGIS (e.g. `GPSKalmanService`, `GeofenceService`).
- Per-device/per-shipment state lives in Redis under `<algo>:state:{id}` with a TTL. Ignore
  out-of-order fixes (offline sync) instead of rewinding state.
- Services that create `AlertEvent`s add them to the session and `flush()`; the caller commits.
- ML artifacts go to `settings.ML_MODEL_DIR` (git-ignored), are trained on first use if missing,
  and can be rebuilt by `scripts/train_models.py`. Save metrics JSON next to the model
  (MAE/RMSE/R² and a naive baseline) for the thesis evaluation chapter.
- Thresholds that operators may change go into `app/core/config.py` settings.

## Pipeline
`app/services/tracking_pipeline.py` order: device lookup → EKF → map matching (clean fixes only)
→ persist `TelemetryLog` → active shipment leg (by `recorded_at`) → geofences → anomalies →
remaining distance + ETA → caller commits → `publish()` to Redis `shipment:{id}:live`.
Keep the `TelemetryResult` schema in sync when adding outputs.

## Tests
- Quantitative: compare against ground truth / baseline (e.g. EKF RMSE ratio on straight and
  hairpin tracks; ETA MAE vs distance/speed baseline). Assert behaviour, not exact floats.
- Use synthetic corridor coordinates (Rasuwagadhi 28.2775/85.3780, Dhunche 28.1110/85.2970,
  Chobhar 27.6615/85.2910). DB/Redis integration tests use the `session`, `redis`,
  `corridor_shipment` fixtures.
- When tuning parameters, record the sweep and the chosen value with a one-line reason in the code comment.
