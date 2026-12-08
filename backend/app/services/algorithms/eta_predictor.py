"""XGBoost dynamic ETA regression for the China–Nepal trade corridor.

Why not distance / speed?
-------------------------
A linear-velocity ETA ignores what dominates cross-border transit time in practice:
customs hold time at Rasuwagadhi/Tatopani (hours to days, heavy-tailed), monsoon
landslide blockages on the Pasang Lhamu and Araniko highways, and severe gradients
that halve truck speeds. Gradient-boosted trees capture these non-linear, interacting
effects without hand-written rules.

Features (order matters, see ``FEATURES``)
------------------------------------------
* ``remaining_distance_km``           along-route distance still to cover
* ``current_speed_kmh``               EKF-estimated instantaneous speed
* ``avg_elevation_grade``             mean absolute road grade ahead (%)
* ``is_monsoon_season``               1 from June to September
* ``customs_clearance_pending_flag``  1 while customs clearance is still ahead or ongoing

Training data
-------------
Until enough real trips are logged, a synthetic generator encodes corridor knowledge:
grade- and monsoon-dependent free-flow speed, a short-horizon momentum term from the
current speed, driver rest breaks, log-normal customs delays (median 5 h), and a
Poisson-style landslide blockage risk growing with distance, grade and monsoon. The same
``train_and_save`` entry point retrains on real historical trips once they exist.
"""

from __future__ import annotations

import json
import logging
import math
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path

import numpy as np
import xgboost as xgb

from app.core.config import settings

logger = logging.getLogger(__name__)

FEATURES = [
    "remaining_distance_km",
    "current_speed_kmh",
    "avg_elevation_grade",
    "is_monsoon_season",
    "customs_clearance_pending_flag",
]
MODEL_FILENAME = "model_eta.json"
METRICS_FILENAME = "model_eta.metrics.json"
KATHMANDU_ALTITUDE_M = 1350.0
CORRIDOR_BASELINE_GRADE = 4.0  # % ; Rasuwagadhi–Kathmandu climbs over Dhunche (~2000 m) en route


def is_monsoon_season(when: datetime) -> bool:
    """Nepal's south-west monsoon: June through September."""
    return 6 <= when.month <= 9


def estimate_avg_grade(
    current_altitude_m: float | None,
    remaining_distance_km: float,
    destination_altitude_m: float = KATHMANDU_ALTITUDE_M,
    baseline: float = CORRIDOR_BASELINE_GRADE,
) -> float:
    """Net grade to the destination (%), floored at the corridor baseline (net grade hides intermediate passes)."""
    if current_altitude_m is None or remaining_distance_km <= 0.5:
        return baseline
    net = abs(current_altitude_m - destination_altitude_m) / (remaining_distance_km * 1000.0) * 100.0
    return float(min(max(net, baseline), 15.0))


def generate_synthetic_dataset(n_samples: int = 20_000, seed: int = 42) -> tuple[np.ndarray, np.ndarray]:
    """Synthetic (X, y_minutes) reflecting China–Nepal highway conditions."""
    rng = np.random.default_rng(seed)
    dist = np.clip(rng.gamma(shape=1.6, scale=70.0, size=n_samples), 0.2, 900.0)
    grade = rng.uniform(0.0, 12.0, n_samples)
    monsoon = (rng.random(n_samples) < 0.33).astype(float)
    customs = (rng.random(n_samples) < 0.35).astype(float)
    moving = rng.random(n_samples) < 0.75
    speed = np.where(moving, np.clip(rng.normal(28, 11, n_samples), 3, 75), 0.0)

    # Free-flow truck speed: degraded by gradient and monsoon road conditions.
    v_free = 42.0 * (1.0 - 0.04 * grade) * np.where(monsoon == 1, 0.75, 1.0)
    # Current speed is informative only over the next ~20 km.
    w = np.exp(-dist / 20.0)
    v_eff = np.where(speed > 0, w * speed + (1 - w) * v_free, v_free)
    v_eff = np.clip(v_eff, 5.0, None)
    drive_min = dist / v_eff * 60.0
    rest_min = np.floor(drive_min / 240.0) * 30.0

    customs_min = np.where(customs == 1, rng.lognormal(math.log(300.0), 0.6, n_samples), 0.0)

    hazard = np.where(monsoon == 1, 0.002 + 0.0006 * grade, 0.0003)
    p_block = 1.0 - np.exp(-dist * hazard)
    block_min = np.where(rng.random(n_samples) < p_block, rng.exponential(240.0, n_samples), 0.0)

    noise = rng.normal(0.0, 0.08 * drive_min + 5.0)
    y = np.clip(drive_min + rest_min + customs_min + block_min + noise, 1.0, None)
    X = np.column_stack([dist, speed, grade, monsoon, customs])
    return X, y


def _naive_eta(X: np.ndarray) -> np.ndarray:
    speed = np.where(X[:, 1] > 1, X[:, 1], 30.0)
    return X[:, 0] / speed * 60.0


def train_and_save(model_dir: str | Path | None = None, n_samples: int = 20_000, seed: int = 42) -> dict:
    """Train on synthetic data, evaluate on a 20 % hold-out, save model + metrics. Returns metrics."""
    out = Path(model_dir or settings.ML_MODEL_DIR)
    out.mkdir(parents=True, exist_ok=True)
    X, y = generate_synthetic_dataset(n_samples, seed)
    rng = np.random.default_rng(seed + 1)
    idx = rng.permutation(len(y))
    split = int(0.8 * len(y))
    tr, te = idx[:split], idx[split:]

    model = xgb.XGBRegressor(
        n_estimators=400,
        max_depth=6,
        learning_rate=0.05,
        subsample=0.9,
        colsample_bytree=0.9,
        min_child_weight=3,
        objective="reg:squarederror",
        random_state=seed,
        n_jobs=2,
    )
    model.fit(X[tr], y[tr], eval_set=[(X[te], y[te])], verbose=False)

    pred = model.predict(X[te])
    naive = _naive_eta(X[te])
    err = pred - y[te]
    metrics = {
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "n_train": int(len(tr)),
        "n_test": int(len(te)),
        "features": FEATURES,
        "mae_minutes": float(np.mean(np.abs(err))),
        "rmse_minutes": float(np.sqrt(np.mean(err**2))),
        "r2": float(1 - np.sum(err**2) / np.sum((y[te] - y[te].mean()) ** 2)),
        "baseline_linear_mae_minutes": float(np.mean(np.abs(naive - y[te]))),
        "feature_importance": {f: float(v) for f, v in zip(FEATURES, model.feature_importances_)},
    }
    model.save_model(out / MODEL_FILENAME)
    (out / METRICS_FILENAME).write_text(json.dumps(metrics, indent=2))
    logger.info("ETA model trained: MAE %.1f min (baseline %.1f)", metrics["mae_minutes"], metrics["baseline_linear_mae_minutes"])
    return metrics


@dataclass(frozen=True)
class EtaPrediction:
    eta_minutes: float
    predicted_eta: datetime
    features: dict[str, float]


class EtaPredictor:
    """Loads ``model_eta.json`` (training it on first use if absent) and predicts arrival times."""

    def __init__(self, model_dir: str | Path | None = None) -> None:
        self.model_dir = Path(model_dir or settings.ML_MODEL_DIR)
        self._model: xgb.XGBRegressor | None = None
        self._lock = threading.Lock()

    @property
    def model_path(self) -> Path:
        return self.model_dir / MODEL_FILENAME

    def _load(self) -> xgb.XGBRegressor:
        with self._lock:
            if self._model is None:
                if not self.model_path.exists():
                    logger.info("No ETA model at %s; training on synthetic corridor data", self.model_path)
                    train_and_save(self.model_dir)
                model = xgb.XGBRegressor()
                model.load_model(self.model_path)
                self._model = model
        return self._model

    def predict_eta_minutes(
        self,
        remaining_distance_km: float,
        current_speed_kmh: float,
        avg_elevation_grade: float,
        is_monsoon_season: bool,
        customs_clearance_pending_flag: bool,
        now: datetime | None = None,
    ) -> EtaPrediction:
        now = now or datetime.now(timezone.utc)
        features = {
            "remaining_distance_km": float(max(remaining_distance_km, 0.0)),
            "current_speed_kmh": float(max(current_speed_kmh, 0.0)),
            "avg_elevation_grade": float(avg_elevation_grade),
            "is_monsoon_season": float(bool(is_monsoon_season)),
            "customs_clearance_pending_flag": float(bool(customs_clearance_pending_flag)),
        }
        if features["remaining_distance_km"] < 0.05 and not customs_clearance_pending_flag:
            minutes = 0.0
        else:
            X = np.array([[features[f] for f in FEATURES]])
            minutes = float(max(self._load().predict(X)[0], 1.0))
        return EtaPrediction(eta_minutes=minutes, predicted_eta=now + timedelta(minutes=minutes), features=features)


@lru_cache
def get_eta_predictor() -> EtaPredictor:
    return EtaPredictor()
