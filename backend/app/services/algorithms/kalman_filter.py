"""Extended Kalman Filter (EKF) for GPS denoising on Himalayan mountain highways.

Problem
-------
Fixes recorded in deep river gorges (Trishuli, Bhote Koshi) along the Pasang Lhamu and
Araniko highways suffer multipath reflections off canyon walls, which produce sudden
coordinate "jumps" of hundreds of metres, plus heavy altitude jitter.

Model
-----
State vector (geodetic, degrees)::

    x = [lat, lon, v_lat, v_lon]^T          v_* in degrees / second

Process model: constant velocity with white-noise acceleration (sigma_a)::

    x_k = F x_{k-1} + w,   F = [[I, dt I], [0, I]]

Measurement model: the receiver reports position and (optionally) scalar ground speed::

    z = h(x) + v,   h(x) = [lat, lon, sqrt((v_lat m_lat)^2 + (v_lon m_lon)^2)]

The speed term is non-linear in the state, hence the *extended* filter: it is linearised
with its Jacobian H = dh/dx at the predicted state. ``m_lat`` / ``m_lon`` are the metres
per degree at the current latitude, so metric noise parameters are converted to degrees
consistently (one degree of longitude is ~98 km at 28 N, not 111 km).

Robustness
----------
* **Innovation gating** — the squared Mahalanobis distance of the position innovation is
  compared with the chi-square 99.9 % quantile for 2 DOF (13.82). Spikes beyond it are
  rejected as multipath and the filter coasts on its prediction.
* **Manoeuvre bound** — a loaded truck cannot leave its predicted path by more than
  ``0.5 * max_accel * dt^2`` (plus 3 sigma of GPS and state error). This physical bound does
  not widen with velocity uncertainty the way the statistical gate does, so 150 m+ spikes
  are rejected even with fixes 10 s apart. A real hairpin (lateral ~0.9 m/s^2) or hard
  braking stays well inside it.
* **Kinematic plausibility gate** — a fix implying travel faster than ``max_speed_kmh``
  since the last filtered position (plus 3 sigma) is rejected even when long gaps have
  inflated the covariance enough to pass the statistical gate.
* **Robust (Huber-style) down-weighting** — a fix that passes the gate but lies beyond the
  95 % quantile (5.99) has its measurement noise inflated by ``d2 / 5.99``. With fixes 10 s
  apart the predicted position is uncertain enough (~90 m) that a 200-300 m multipath spike
  can pass the gate; without down-weighting it drags the velocity estimate to the speed
  limit and the following good fixes are rejected one after another.
* **Fast re-lock** — rejected fixes that are kinematically consistent with *each other*
  mean the filter, not the receiver, is wrong: after ``relock_after_consistent_rejects`` of
  them the filter re-initialises on the latest one, with the velocity implied by the chain.
* **Re-initialisation** — after ``MAX_CONSECUTIVE_REJECTS`` rejections the vehicle has
  genuinely moved (e.g. leaving a tunnel), and the filter re-locks onto the measurements.
  Gaps longer than ``MAX_GAP_SECONDS`` also re-initialise, because velocity is stale.
* **Altitude** — filtered by an independent scalar Kalman filter (random-walk model) with
  its own 4-sigma gate, removing the vertical jitter typical of poor satellite geometry.

Per-device filter state is persisted in Redis, so successive HTTP requests (or worker
processes) continue the same filter.
"""

from __future__ import annotations

import json
import math
import uuid
from dataclasses import dataclass
from datetime import datetime

import numpy as np
from redis.asyncio import Redis

from app.services.algorithms.geodesy import haversine_m, metres_per_degree

CHI2_2DOF_999 = 13.815510557964274  # chi-square quantile, 2 DOF, p = 0.999
CHI2_2DOF_95 = 5.991  # soft gate: beyond it a fix is down-weighted, not trusted fully


@dataclass(frozen=True)
class EKFConfig:
    # sigma_a: white-noise acceleration. Swept on simulated corridor trips (fixes every 10 s, 4 % multipath
    # spikes) and 35 m-radius hairpins (scripts/evaluate.py): 0.5 m/s^2 follows the hairpins without false
    # rejections and gives the lowest corridor error that still does; 0.3 lags on switchbacks, 0.8+ lets
    # medium spikes through.
    accel_noise_mps2: float = 0.5
    max_speed_kmh: float = 120.0  # physical limit for loaded trucks on the corridor
    max_accel_mps2: float = 1.5  # loaded truck on mountain roads: sustained braking/turning beyond this is not physical
    default_gps_sigma_m: float = 15.0  # used when the device reports no accuracy
    min_gps_sigma_m: float = 5.0
    speed_sigma_mps: float = 1.5
    initial_speed_sigma_mps: float = 15.0
    altitude_process_mps: float = 1.0  # max plausible climb rate ~1 m/s on the corridor
    altitude_sigma_m: float = 20.0  # GPS vertical error ~1.5x horizontal
    gate_threshold: float = CHI2_2DOF_999
    soft_gate_threshold: float = CHI2_2DOF_95
    relock_after_consistent_rejects: int = 3  # 2 lets two chance-aligned spikes re-lock the filter
    max_consecutive_rejects: int = 5
    max_gap_seconds: float = 600.0
    min_speed_for_jacobian_mps: float = 0.5


@dataclass(frozen=True)
class FilterResult:
    filtered_lat: float
    filtered_lon: float
    estimated_speed_kmh: float
    filtered_altitude_m: float | None
    is_outlier: bool
    reinitialized: bool
    out_of_order: bool = False

    def as_tuple(self) -> tuple[float, float, float]:
        return self.filtered_lat, self.filtered_lon, self.estimated_speed_kmh


class ExtendedKalmanFilter:
    """Pure-numpy EKF over ``[lat, lon, v_lat, v_lon]``. Stateless w.r.t. storage (see ``to_dict``)."""

    def __init__(self, config: EKFConfig | None = None) -> None:
        self.cfg = config or EKFConfig()
        self.x: np.ndarray | None = None
        self.P: np.ndarray | None = None
        self.t: float | None = None  # epoch seconds of the last processed fix
        self.alt: float | None = None
        self.alt_var: float | None = None
        self.rejects: int = 0
        self.last_reject: tuple[float, float, float] | None = None  # (lat, lon, t) of the last rejected fix
        self.consistent_rejects: int = 0  # length of the current chain of mutually consistent rejects

    # ------------------------------------------------------------------ persistence
    def to_dict(self) -> dict:
        return {
            "x": None if self.x is None else self.x.tolist(),
            "P": None if self.P is None else self.P.tolist(),
            "t": self.t,
            "alt": self.alt,
            "alt_var": self.alt_var,
            "rejects": self.rejects,
            "last_reject": None if self.last_reject is None else list(self.last_reject),
            "consistent_rejects": self.consistent_rejects,
        }

    @classmethod
    def from_dict(cls, data: dict, config: EKFConfig | None = None) -> "ExtendedKalmanFilter":
        f = cls(config)
        if data.get("x") is not None:
            f.x = np.asarray(data["x"], dtype=float)
            f.P = np.asarray(data["P"], dtype=float)
        f.t = data.get("t")
        f.alt = data.get("alt")
        f.alt_var = data.get("alt_var")
        f.rejects = int(data.get("rejects", 0))
        lr = data.get("last_reject")
        f.last_reject = None if lr is None else (float(lr[0]), float(lr[1]), float(lr[2]))
        f.consistent_rejects = int(data.get("consistent_rejects", 0))
        return f

    # ------------------------------------------------------------------ helpers
    @property
    def initialized(self) -> bool:
        return self.x is not None

    def speed_mps(self) -> float:
        if self.x is None:
            return 0.0
        m_lat, m_lon = metres_per_degree(self.x[0])
        return math.hypot(self.x[2] * m_lat, self.x[3] * m_lon)

    def _initialize(self, lat: float, lon: float, t: float, sigma_m: float) -> None:
        m_lat, m_lon = metres_per_degree(lat)
        sv = self.cfg.initial_speed_sigma_mps
        self.x = np.array([lat, lon, 0.0, 0.0])
        self.P = np.diag([(sigma_m / m_lat) ** 2, (sigma_m / m_lon) ** 2, (sv / m_lat) ** 2, (sv / m_lon) ** 2])
        self.t = t
        self.rejects = 0
        self.last_reject = None
        self.consistent_rejects = 0

    def _process_noise(self, dt: float, m_lat: float, m_lon: float) -> np.ndarray:
        """Discrete white-noise-acceleration Q, converted from metres to degrees per axis."""
        q = self.cfg.accel_noise_mps2**2
        block = np.array([[dt**4 / 4, dt**3 / 2], [dt**3 / 2, dt**2]]) * q
        Q = np.zeros((4, 4))
        for pos, vel, scale in ((0, 2, m_lat), (1, 3, m_lon)):
            Q[np.ix_([pos, vel], [pos, vel])] = block / scale**2
        return Q

    def _predict(self, dt: float, m_lat: float, m_lon: float) -> tuple[np.ndarray, np.ndarray]:
        F = np.eye(4)
        F[0, 2] = F[1, 3] = dt
        x_pred = F @ self.x
        P_pred = F @ self.P @ F.T + self._process_noise(dt, m_lat, m_lon)
        return x_pred, P_pred

    def _update_altitude(self, altitude_m: float | None, dt: float) -> None:
        if altitude_m is None:
            return
        r = self.cfg.altitude_sigma_m**2
        if self.alt is None or self.alt_var is None:
            self.alt, self.alt_var = altitude_m, r
            return
        var_pred = self.alt_var + (self.cfg.altitude_process_mps**2) * max(dt, 1.0)
        innov = altitude_m - self.alt
        s = var_pred + r
        if innov**2 > 16 * s:  # 4-sigma gate: altitude spike
            self.alt_var = var_pred
            return
        k = var_pred / s
        self.alt = self.alt + k * innov
        self.alt_var = (1 - k) * var_pred

    # ------------------------------------------------------------------ main step
    def step(
        self,
        lat: float,
        lon: float,
        t: float,
        speed_kmh: float | None = None,
        altitude_m: float | None = None,
        accuracy_m: float | None = None,
    ) -> FilterResult:
        cfg = self.cfg
        sigma = max(accuracy_m or cfg.default_gps_sigma_m, cfg.min_gps_sigma_m)

        if self.initialized and self.t is not None and t <= self.t:
            # Late or duplicate fix (offline sync interleaving): never rewind the filter.
            return FilterResult(lat, lon, speed_kmh or 0.0, altitude_m, False, False, out_of_order=True)

        if not self.initialized or self.t is None or (t - self.t) > cfg.max_gap_seconds:
            self._initialize(lat, lon, t, sigma)
            self._update_altitude(altitude_m, 0.0)
            return FilterResult(lat, lon, speed_kmh or 0.0, self.alt, False, True)

        dt = t - self.t
        m_lat, m_lon = metres_per_degree(self.x[0])
        x_pred, P_pred = self._predict(dt, m_lat, m_lon)

        # Position-only innovation gate (multipath spike rejection).
        H_pos = np.zeros((2, 4))
        H_pos[0, 0] = H_pos[1, 1] = 1.0
        R_pos = np.diag([(sigma / m_lat) ** 2, (sigma / m_lon) ** 2])
        y_pos = np.array([lat, lon]) - H_pos @ x_pred
        S_pos = H_pos @ P_pred @ H_pos.T + R_pos
        d2 = float(y_pos @ np.linalg.solve(S_pos, y_pos))
        max_mps = cfg.max_speed_kmh / 3.6
        implausible = haversine_m(lat, lon, self.x[0], self.x[1]) > max_mps * dt + 3 * sigma
        # Physical manoeuvre bound on the innovation (metres), independent of the velocity covariance.
        pos_var_m2 = float(self.P[0, 0] * m_lat**2 + self.P[1, 1] * m_lon**2)
        innovation_m = math.hypot(y_pos[0] * m_lat, y_pos[1] * m_lon)
        implausible |= innovation_m > 0.5 * cfg.max_accel_mps2 * dt**2 + 3 * math.sqrt(sigma**2 + pos_var_m2)

        self.t = t
        self._update_altitude(altitude_m, dt)

        if d2 > cfg.gate_threshold or implausible:
            self.rejects += 1
            prev = self.last_reject
            consistent = prev is not None and haversine_m(lat, lon, prev[0], prev[1]) <= max_mps * (t - prev[2]) + 3 * sigma
            if consistent:
                self.consistent_rejects += 1
                self.last_reject = (lat, lon, t)
            elif self.consistent_rejects < 2:
                # Start a new chain here (the previous head was a lone spike, or there was none).
                self.consistent_rejects = 1
                self.last_reject = (lat, lon, t)
            # else: a stray spike inside an established chain is skipped, not allowed to reset it.
            if self.consistent_rejects >= cfg.relock_after_consistent_rejects or self.rejects >= cfg.max_consecutive_rejects:
                self._initialize(lat, lon, t, sigma)
                if consistent and prev is not None and t > prev[2]:
                    # The rejected chain is the truth: start with its velocity rather than standing still.
                    self.x[2:] = [(lat - prev[0]) / (t - prev[2]), (lon - prev[1]) / (t - prev[2])]
                    speed = self.speed_mps()
                    if speed > max_mps:
                        self.x[2:] *= max_mps / speed
                return FilterResult(lat, lon, self.speed_mps() * 3.6 if consistent else speed_kmh or 0.0, self.alt, False, True)
            self.x, self.P = x_pred, P_pred
            return FilterResult(
                float(self.x[0]), float(self.x[1]), self.speed_mps() * 3.6, self.alt, True, False
            )

        self.rejects = 0
        self.last_reject = None
        self.consistent_rejects = 0
        # Huber-style robust weighting: trust a surprising (but not rejected) fix proportionally less.
        inflate = d2 / cfg.soft_gate_threshold if d2 > cfg.soft_gate_threshold else 1.0

        # Full EKF update, including the non-linear speed measurement when available.
        z = [lat, lon]
        h = [x_pred[0], x_pred[1]]
        rows = [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0]]
        r_diag = [inflate * (sigma / m_lat) ** 2, inflate * (sigma / m_lon) ** 2]

        a, b = x_pred[2] * m_lat, x_pred[3] * m_lon
        s_pred = math.hypot(a, b)
        if speed_kmh is not None and s_pred > cfg.min_speed_for_jacobian_mps:
            z.append(speed_kmh / 3.6)
            h.append(s_pred)
            # d|v|/dv_lat = a*m_lat/|v|, d|v|/dv_lon = b*m_lon/|v|  (d m_lon/d lat neglected: < 1e-4 relative)
            rows.append([0.0, 0.0, a * m_lat / s_pred, b * m_lon / s_pred])
            r_diag.append(cfg.speed_sigma_mps**2)

        H = np.array(rows)
        R = np.diag(r_diag)
        y = np.array(z) - np.array(h)
        S = H @ P_pred @ H.T + R
        K = P_pred @ H.T @ np.linalg.inv(S)
        self.x = x_pred + K @ y
        # Joseph form keeps P symmetric positive-definite under round-off.
        I_KH = np.eye(4) - K @ H
        self.P = I_KH @ P_pred @ I_KH.T + K @ R @ K.T

        # Constrain the velocity estimate to the physical limit.
        speed = self.speed_mps()
        if speed > max_mps:
            self.x[2:] *= max_mps / speed

        return FilterResult(float(self.x[0]), float(self.x[1]), self.speed_mps() * 3.6, self.alt, False, False)


class GPSKalmanService:
    """Runs one EKF per device, persisting its state in Redis between requests."""

    KEY = "ekf:state:{device_id}"
    LOCK = "ekf:lock:{device_id}"
    TTL_SECONDS = 24 * 3600

    def __init__(self, redis: Redis, config: EKFConfig | None = None) -> None:
        self.redis = redis
        self.config = config or EKFConfig()

    async def process(
        self,
        device_id: uuid.UUID,
        lat: float,
        lon: float,
        recorded_at: datetime,
        speed_kmh: float | None = None,
        altitude_m: float | None = None,
        accuracy_m: float | None = None,
    ) -> FilterResult:
        key = self.KEY.format(device_id=device_id)
        # Serialise concurrent fixes from the same device so state updates are not lost.
        async with self.redis.lock(self.LOCK.format(device_id=device_id), timeout=10, blocking_timeout=10):
            raw = await self.redis.get(key)
            ekf = ExtendedKalmanFilter.from_dict(json.loads(raw), self.config) if raw else ExtendedKalmanFilter(self.config)
            result = ekf.step(lat, lon, recorded_at.timestamp(), speed_kmh, altitude_m, accuracy_m)
            if not result.out_of_order:
                await self.redis.set(key, json.dumps(ekf.to_dict()), ex=self.TTL_SECONDS)
        return result

    async def reset(self, device_id: uuid.UUID) -> None:
        await self.redis.delete(self.KEY.format(device_id=device_id))
