"""Cargo security & route anomaly detection (hybrid rules + Isolation Forest).

Two complementary detectors run on every filtered fix:

1. **Deterministic spatial rules** (explainable, matching operator SLAs)
   * *Unscheduled prolonged stop* — the vehicle stays within ``STOP_RADIUS_M`` of a stop
     anchor at < 3 km/h for more than ``LONG_STOP_THRESHOLD_MINUTES`` (default 2 h) while
     outside every geofence (rest areas, dry ports and customs yards are sanctioned stops).
   * *Off-route deviation* — the geodesic distance to the shipment's planned corridor
     exceeds ``ROUTE_DEVIATION_THRESHOLD_M`` (default 500 m) for ``DEVIATION_CONFIRM_POINTS``
     consecutive fixes, with hysteresis (re-armed only after returning within 60 %).
   * *Tamper* — the container's ambient-light sensor reports the door opening outside
     origin, customs and destination zones.

2. **Isolation Forest** (Liu, Ting & Zhou, 2008) over the behavioural feature vector
   ``[speed_kmh, log1p(stop_minutes), log1p(route_offset_m), sin(hour), cos(hour)]``
   (hour in Nepal time). Anomalies need fewer random splits to isolate, so short average
   path length => high anomaly score. It is trained on synthetic *normal* corridor
   behaviour (daytime driving near the route, short tea/traffic/check-post stops) and
   escalates *softer* situations to alerts: a >= 1 h stop or a sustained >= 250 m
   deviation is flagged early only when the forest also considers it an outlier
   (e.g. a long stop at 2 a.m. on a landslide-prone stretch).

Per-shipment detector state (stop anchor, deviation counter, door state) lives in Redis.
"""

from __future__ import annotations

import json
import logging
import math
import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path

import joblib
import numpy as np
from redis.asyncio import Redis
from sklearn.ensemble import IsolationForest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models import AlertEvent, AlertEventType, Geofence, Shipment, ZoneType
from app.services.algorithms.geodesy import haversine_m

logger = logging.getLogger(__name__)

NEPAL_TZ = timezone(timedelta(hours=5, minutes=45))
IFOREST_FILENAME = "anomaly_iforest.joblib"

STOP_SPEED_KMH = 3.0
STOP_RADIUS_M = 150.0
DEVIATION_CONFIRM_POINTS = 3
SOFT_STOP_MINUTES = 60.0
SOFT_DEVIATION_M = 250.0
DOOR_AUTHORISED_ZONES = {ZoneType.ORIGIN, ZoneType.CUSTOMS_YARD, ZoneType.DESTINATION}


def behaviour_features(speed_kmh: float, stop_minutes: float, route_offset_m: float | None, when: datetime) -> list[float]:
    hour = when.astimezone(NEPAL_TZ)
    h = hour.hour + hour.minute / 60.0
    angle = 2 * math.pi * h / 24.0
    return [
        float(speed_kmh),
        math.log1p(max(stop_minutes, 0.0)),
        math.log1p(max(route_offset_m or 0.0, 0.0)),
        math.sin(angle),
        math.cos(angle),
    ]


def generate_normal_behaviour(n_samples: int = 6000, seed: int = 7) -> np.ndarray:
    """Synthetic normal trucking behaviour on the Rasuwagadhi–Kathmandu corridor."""
    rng = np.random.default_rng(seed)
    moving = rng.random(n_samples) < 0.7
    hours = np.where(moving, rng.uniform(5, 21, n_samples), rng.uniform(0, 24, n_samples))
    speed = np.where(moving, np.clip(rng.normal(30, 10, n_samples), 5, 70), rng.uniform(0, 3, n_samples))
    stop = np.where(moving, 0.0, np.clip(rng.exponential(20, n_samples), 0, 90))
    offset = np.abs(rng.normal(0, 40, n_samples))
    angle = 2 * np.pi * hours / 24.0
    return np.column_stack([speed, np.log1p(stop), np.log1p(offset), np.sin(angle), np.cos(angle)])


class IsolationForestModel:
    def __init__(self, model_dir: str | Path | None = None) -> None:
        self.path = Path(model_dir or settings.ML_MODEL_DIR) / IFOREST_FILENAME
        self._model: IsolationForest | None = None
        self._lock = threading.Lock()

    def train_and_save(self, seed: int = 7) -> IsolationForest:
        model = IsolationForest(n_estimators=200, contamination=0.01, random_state=seed)
        model.fit(generate_normal_behaviour(seed=seed))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(model, self.path)
        return model

    def _load(self) -> IsolationForest:
        with self._lock:
            if self._model is None:
                if self.path.exists():
                    self._model = joblib.load(self.path)
                else:
                    logger.info("No Isolation Forest at %s; training on synthetic normal behaviour", self.path)
                    self._model = self.train_and_save()
        return self._model

    def score(self, features: list[float]) -> tuple[float, bool]:
        """Return ``(anomaly_score, is_outlier)``; score > 0 means more anomalous than the fitted threshold."""
        model = self._load()
        decision = float(model.decision_function(np.array([features]))[0])
        return -decision, decision < 0


@lru_cache
def get_isolation_forest() -> IsolationForestModel:
    return IsolationForestModel()


@dataclass
class AnomalyAssessment:
    events: list[AlertEvent] = field(default_factory=list)
    ml_score: float = 0.0
    is_ml_outlier: bool = False
    stop_minutes: float = 0.0
    route_offset_m: float | None = None


class AnomalyDetector:
    STATE_KEY = "anomaly:state:{shipment_id}"
    STATE_TTL_SECONDS = 7 * 24 * 3600

    def __init__(self, session: AsyncSession, redis: Redis, model: IsolationForestModel | None = None) -> None:
        self.session = session
        self.redis = redis
        self.model = model or get_isolation_forest()
        self.long_stop_minutes = float(settings.LONG_STOP_THRESHOLD_MINUTES)
        self.deviation_m = float(settings.ROUTE_DEVIATION_THRESHOLD_M)

    async def _load_state(self, shipment_id: uuid.UUID) -> dict:
        raw = await self.redis.get(self.STATE_KEY.format(shipment_id=shipment_id))
        return json.loads(raw) if raw else {}

    async def _save_state(self, shipment_id: uuid.UUID, state: dict) -> None:
        await self.redis.set(self.STATE_KEY.format(shipment_id=shipment_id), json.dumps(state), ex=self.STATE_TTL_SECONDS)

    async def evaluate(
        self,
        shipment: Shipment,
        lat: float,
        lon: float,
        speed_kmh: float,
        recorded_at: datetime,
        inside_geofences: list[Geofence],
        route_offset_m: float | None = None,
        door_open: bool | None = None,
        device_id: uuid.UUID | None = None,
    ) -> AnomalyAssessment:
        state = await self._load_state(shipment.shipment_id)
        t = recorded_at.timestamp()
        if state.get("last_t") and t <= state["last_t"]:
            return AnomalyAssessment(route_offset_m=route_offset_m)  # out-of-order fix: no state rewind
        state["last_t"] = t

        in_any_zone = bool(inside_geofences)
        zone_types = {g.zone_type for g in inside_geofences}
        base = {"latitude": lat, "longitude": lon, "speed_kmh": round(speed_kmh, 1)}
        if device_id:
            base["device_id"] = str(device_id)

        # ---------------------------------------------------------------- stop tracking
        stop = state.get("stop")
        if speed_kmh < STOP_SPEED_KMH:
            if not stop or haversine_m(lat, lon, stop["lat"], stop["lon"]) > STOP_RADIUS_M:
                stop = {"lat": lat, "lon": lon, "since": t, "alerted": False}
        elif not stop or haversine_m(lat, lon, stop["lat"], stop["lon"]) > STOP_RADIUS_M or speed_kmh >= 5.0:
            stop = None
        state["stop"] = stop
        stop_minutes = (t - stop["since"]) / 60.0 if stop else 0.0

        ml_score, is_outlier = self.model.score(behaviour_features(speed_kmh, stop_minutes, route_offset_m, recorded_at))
        result = AnomalyAssessment(
            ml_score=ml_score, is_ml_outlier=is_outlier, stop_minutes=stop_minutes, route_offset_m=route_offset_m
        )
        ml = {"isolation_forest_score": round(ml_score, 4), "isolation_forest_outlier": is_outlier}

        # ---------------------------------------------------------------- long stop
        if stop and not stop["alerted"] and not in_any_zone:
            trigger = None
            if stop_minutes > self.long_stop_minutes:
                trigger = "rule"
            elif stop_minutes >= SOFT_STOP_MINUTES and is_outlier:
                trigger = "isolation_forest"
            if trigger:
                stop["alerted"] = True
                result.events.append(
                    self._event(
                        shipment,
                        AlertEventType.LONG_STOP_ANOMALY,
                        recorded_at,
                        {
                            **base,
                            **ml,
                            "trigger": trigger,
                            "stop_minutes": round(stop_minutes, 1),
                            "stopped_since": datetime.fromtimestamp(stop["since"], timezone.utc).isoformat(),
                        },
                    )
                )

        # ---------------------------------------------------------------- route deviation
        dev = state.get("deviation") or {"count": 0, "alerted": False}
        if route_offset_m is not None and not in_any_zone:
            hard = route_offset_m > self.deviation_m
            soft = route_offset_m > SOFT_DEVIATION_M and is_outlier
            if hard or soft:
                dev["count"] += 1
                if dev["count"] >= DEVIATION_CONFIRM_POINTS and not dev["alerted"]:
                    dev["alerted"] = True
                    result.events.append(
                        self._event(
                            shipment,
                            AlertEventType.ROUTE_DEVIATION,
                            recorded_at,
                            {
                                **base,
                                **ml,
                                "trigger": "rule" if hard else "isolation_forest",
                                "route_offset_m": round(route_offset_m, 1),
                                "threshold_m": self.deviation_m,
                            },
                        )
                    )
            elif route_offset_m < 0.6 * self.deviation_m:
                dev = {"count": 0, "alerted": False}  # back on corridor: re-arm
        elif in_any_zone:
            dev = {"count": 0, "alerted": False}
        state["deviation"] = dev

        # ---------------------------------------------------------------- tamper (light sensor)
        if door_open is not None:
            if door_open and not state.get("door_open") and not (zone_types & DOOR_AUTHORISED_ZONES):
                result.events.append(
                    self._event(
                        shipment,
                        AlertEventType.TAMPER_ALERT,
                        recorded_at,
                        {**base, "reason": "container door opened outside an authorised zone"},
                    )
                )
            state["door_open"] = door_open

        if result.events:
            self.session.add_all(result.events)
            await self.session.flush()
        await self._save_state(shipment.shipment_id, state)
        return result

    @staticmethod
    def _event(shipment: Shipment, event_type: AlertEventType, occurred_at: datetime, details: dict) -> AlertEvent:
        return AlertEvent(
            shipment_id=shipment.shipment_id,
            geofence_id=None,
            event_type=event_type,
            occurred_at=occurred_at,
            details=details,
        )
