"""Reproducible evaluation of the tracking algorithms (numbers and plot data for the report).

    docker compose exec backend python -m scripts.evaluate                 # print tables, write JSON + CSV
    docker compose exec backend python -m scripts.evaluate --trips 10      # quicker

Everything is seeded and synthetic (no database needed), so results are identical on every run:

1. EKF denoising on simulated Rasuwagadhi–Kathmandu trips with Gaussian GPS noise and multipath spikes,
   compared with raw GPS and a 5-point moving average.
2. Haversine vs Vincenty distances along the corridor.
3. XGBoost ETA vs the distance/speed baseline, overall and per condition.
4. Rules vs Isolation Forest vs the hybrid used by the anomaly detector, on labelled scenarios.
5. DBSCAN stop-hotspot recovery and its sensitivity to the neighbourhood radius.

Output: ``<out>/evaluation.json`` and CSV files for pgfplots (default ``ml_models/evaluation``).
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import tempfile
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import xgboost as xgb

from app.services.algorithms.anomaly_detector import (
    NEPAL_TZ,
    SOFT_DEVIATION_M,
    SOFT_STOP_MINUTES,
    IsolationForestModel,
    behaviour_features,
    generate_normal_behaviour,
)
from app.services.algorithms.eta_predictor import FEATURES, _naive_eta, generate_synthetic_dataset, train_and_save
from app.services.algorithms.geodesy import haversine_m, metres_per_degree, vincenty_m
from app.services.algorithms.kalman_filter import ExtendedKalmanFilter
from app.services.algorithms.stop_clustering import StopPoint, cluster_stops
from scripts.seed_data import ARANIKO_CORRIDOR, CORRIDOR

LONG_STOP_MINUTES = 120.0
DEVIATION_M = 500.0


# --------------------------------------------------------------------------------------------- helpers

def _write_csv(path: Path, header: list[str], rows: list[list]) -> None:
    with path.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def _polyline_length_m(points: list[tuple[float, float]], fn) -> float:
    return sum(fn(*points[i - 1], *points[i]) for i in range(1, len(points)))


def _densify(points: list[tuple[float, float]], step_m: float = 25.0) -> np.ndarray:
    """Corridor vertices -> evenly spaced points (lat, lon) and cumulative distance."""
    out = [points[0]]
    for (a_lat, a_lon), (b_lat, b_lon) in zip(points, points[1:]):
        n = max(1, int(haversine_m(a_lat, a_lon, b_lat, b_lon) // step_m))
        for k in range(1, n + 1):
            f = k / n
            out.append((a_lat + f * (b_lat - a_lat), a_lon + f * (b_lon - a_lon)))
    arr = np.array(out)
    seg = [haversine_m(*arr[i - 1], *arr[i]) for i in range(1, len(arr))]
    return arr, np.concatenate([[0.0], np.cumsum(seg)])


# --------------------------------------------------------------------------------------------- 1. EKF

def simulate_trip(rng: np.random.Generator, dense: np.ndarray, cum: np.ndarray, dt: float = 10.0,
                  duration_s: float = 3 * 3600, sigma_m: float = 12.0, spike_rate: float = 0.04):
    """Ground truth + noisy fixes for a truck driving the corridor with speed changes and short stops."""
    t, s, v = 0.0, 0.0, 8.0
    truth, fixes, spikes, speeds = [], [], [], []
    stop_left = 0.0
    while t < duration_s and s < cum[-1]:
        if stop_left > 0:
            stop_left -= dt
            v = 0.0
        else:
            if rng.random() < 0.004:  # tea stop / check-post / oncoming traffic
                stop_left = rng.uniform(60, 600)
            target = rng.uniform(4, 12)  # 15-43 km/h on the mountain highway
            v = float(np.clip(v + 0.15 * (target - v) + rng.normal(0, 0.4), 0, 14))
        s = min(s + v * dt, cum[-1])
        i = int(np.searchsorted(cum, s))
        i = min(max(i, 1), len(cum) - 1)
        f = (s - cum[i - 1]) / max(cum[i] - cum[i - 1], 1e-9)
        lat, lon = dense[i - 1] + f * (dense[i] - dense[i - 1])
        m_lat, m_lon = metres_per_degree(lat)
        is_spike = rng.random() < spike_rate
        if is_spike:  # multipath reflection off a gorge wall
            r, a = rng.uniform(150, 1000), rng.uniform(0, 2 * math.pi)
            dn, de = r * math.cos(a), r * math.sin(a)
        else:
            dn, de = rng.normal(0, sigma_m, 2)
        truth.append((lat, lon))
        fixes.append((lat + dn / m_lat, lon + de / m_lon, t))
        spikes.append(is_spike)
        speeds.append(v * 3.6)
        t += dt
    return np.array(truth), np.array(fixes), np.array(spikes), np.array(speeds)


def _err_m(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    return np.array([haversine_m(*p, *q) for p, q in zip(a, b)])


def evaluate_ekf(n_trips: int, out: Path) -> dict:
    dense, cum = _densify(CORRIDOR)
    raw_e, ma_e, ekf_e, clean_mask, spike_mask = [], [], [], [], []
    caught, false_rej, speed_err, step_us = 0, 0, [], []
    sample = None
    for k in range(n_trips):
        rng = np.random.default_rng(1000 + k)
        truth, fixes, spikes, speeds = simulate_trip(rng, dense, cum)
        ekf = ExtendedKalmanFilter()
        filt = []
        for (lat, lon, t), is_spike, v in zip(fixes, spikes, speeds):
            t0 = time.perf_counter()
            r = ekf.step(lat, lon, t, accuracy_m=12.0)
            step_us.append((time.perf_counter() - t0) * 1e6)
            filt.append((r.filtered_lat, r.filtered_lon))
            caught += int(r.is_outlier and is_spike)
            false_rej += int(r.is_outlier and not is_spike)
            if not r.reinitialized:
                speed_err.append(abs(r.estimated_speed_kmh - v))
        filt = np.array(filt)
        # causal 5-point moving average of the raw fixes (what a naive tracker would draw)
        ma = np.array([fixes[max(0, i - 4): i + 1, :2].mean(axis=0) for i in range(len(fixes))])
        raw_e.append(_err_m(fixes[:, :2], truth))
        ma_e.append(_err_m(ma, truth))
        ekf_e.append(_err_m(filt, truth))
        spike_mask.append(spikes)
        if k == 0:
            sample = (truth, fixes, filt, spikes)

    raw_e, ma_e, ekf_e = map(np.concatenate, (raw_e, ma_e, ekf_e))
    spike_mask = np.concatenate(spike_mask)
    clean = ~spike_mask

    def stats(e: np.ndarray) -> dict:
        return {"mean_m": float(e.mean()), "rmse_m": float(np.sqrt((e**2).mean())), "p95_m": float(np.percentile(e, 95)),
                "max_m": float(e.max())}

    result = {
        "trips": n_trips,
        "fixes": int(len(raw_e)),
        "spikes": int(spike_mask.sum()),
        "raw": stats(raw_e),
        "moving_average": stats(ma_e),
        "ekf": stats(ekf_e),
        "raw_clean_only": stats(raw_e[clean]),
        "ekf_clean_only": stats(ekf_e[clean]),
        "spikes_rejected_pct": 100.0 * caught / max(spike_mask.sum(), 1),
        "clean_fixes_rejected_pct": 100.0 * false_rej / max(clean.sum(), 1),
        "speed_mae_kmh": float(np.mean(speed_err)),
        "step_time_us_median": float(np.median(step_us)),
    }

    # Plot data: a 30-minute window of trip 0 in local metres (east/north of the first truth point).
    truth, fixes, filt, spikes = sample
    lo, hi = 300, 480
    lat0, lon0 = truth[lo]
    m_lat, m_lon = metres_per_degree(lat0)
    rows = []
    for i in range(lo, hi):
        rows.append([round((truth[i][1] - lon0) * m_lon, 1), round((truth[i][0] - lat0) * m_lat, 1),
                     round((fixes[i][1] - lon0) * m_lon, 1), round((fixes[i][0] - lat0) * m_lat, 1),
                     round((filt[i][1] - lon0) * m_lon, 1), round((filt[i][0] - lat0) * m_lat, 1), int(spikes[i])])
    _write_csv(out / "ekf_track.csv", ["true_e", "true_n", "raw_e", "raw_n", "ekf_e", "ekf_n", "spike"], rows)
    _write_csv(out / "ekf_errors.csv", ["method", "mean", "rmse", "p95"],
               [[name, round(result[key]["mean_m"], 1), round(result[key]["rmse_m"], 1), round(result[key]["p95_m"], 1)]
                for name, key in (("Raw GPS", "raw"), ("Moving average", "moving_average"), ("EKF", "ekf"))])
    return result


# --------------------------------------------------------------------------------------------- 2. geodesy

def evaluate_geodesy() -> dict:
    out = {}
    for name, pts in (("rasuwagadhi", CORRIDOR), ("tatopani", ARANIKO_CORRIDOR)):
        h, v = _polyline_length_m(pts, haversine_m), _polyline_length_m(pts, vincenty_m)
        out[name] = {"haversine_km": h / 1000, "vincenty_km": v / 1000, "difference_m": h - v,
                     "difference_pct": 100 * (h - v) / v}
    n = 20000
    rng = np.random.default_rng(3)
    pairs = rng.uniform([27.5, 85.0, 27.5, 85.0], [28.4, 86.0, 28.4, 86.0], size=(n, 4))
    for fn in (haversine_m, vincenty_m):
        t0 = time.perf_counter()
        for p in pairs:
            fn(*p)
        out[f"{fn.__name__}_us_per_call"] = (time.perf_counter() - t0) / n * 1e6
    rel = [abs(haversine_m(*p) - vincenty_m(*p)) / max(vincenty_m(*p), 1) * 100 for p in pairs[:5000]]
    out["max_relative_difference_pct"] = float(max(rel))
    return out


# --------------------------------------------------------------------------------------------- 3. ETA

def evaluate_eta(out: Path, history_metrics: Path | None) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        metrics = train_and_save(tmp)  # synthetic only: reproducible without a database
        model = xgb.XGBRegressor()
        model.load_model(Path(tmp) / "model_eta.json")
    X, y = generate_synthetic_dataset(20_000, 42)
    idx = np.random.default_rng(43).permutation(len(y))
    te = idx[int(0.8 * len(y)):]
    Xt, yt = X[te], y[te]
    pred, base = model.predict(Xt), _naive_eta(Xt)

    def mae(mask):
        return float(np.mean(np.abs(pred[mask] - yt[mask]))), float(np.mean(np.abs(base[mask] - yt[mask]))), int(mask.sum())

    dist = Xt[:, 0]
    groups = {
        "Customs pending": Xt[:, 4] == 1,
        "No customs hold": Xt[:, 4] == 0,
        "Monsoon": Xt[:, 3] == 1,
        "Dry season": Xt[:, 3] == 0,
        "Under 50 km": dist < 50,
        "50--150 km": (dist >= 50) & (dist < 150),
        "Over 150 km": dist >= 150,
    }
    breakdown = {k: dict(zip(("xgb_mae", "baseline_mae", "n"), mae(m))) for k, m in groups.items()}
    _write_csv(out / "eta_breakdown.csv", ["group", "xgb", "baseline"],
               [[k, round(v["xgb_mae"], 1), round(v["baseline_mae"], 1)] for k, v in breakdown.items()])
    sample = np.random.default_rng(5).choice(len(yt), 400, replace=False)
    _write_csv(out / "eta_scatter.csv", ["actual_h", "xgb_h", "baseline_h"],
               [[round(yt[i] / 60, 2), round(float(pred[i]) / 60, 2), round(float(base[i]) / 60, 2)] for i in sample])
    result = {
        "synthetic": {k: metrics[k] for k in ("n_train", "n_test", "mae_minutes", "rmse_minutes", "r2",
                                             "baseline_linear_mae_minutes", "feature_importance")},
        "breakdown": breakdown,
        "within_60_min_pct": float(np.mean(np.abs(pred - yt) <= 60) * 100),
        "within_120_min_pct": float(np.mean(np.abs(pred - yt) <= 120) * 100),
    }
    if history_metrics and history_metrics.exists():
        hist = json.loads(history_metrics.read_text()).get("history_holdout")
        if hist:
            result["history_holdout"] = hist
    _write_csv(out / "eta_importance.csv", ["feature", "importance"],
               [[f, round(metrics["feature_importance"][f], 4)] for f in FEATURES])
    return result


# --------------------------------------------------------------------------------------------- 4. anomalies

def _at(hour: float) -> datetime:
    base = datetime(2026, 7, 15, tzinfo=NEPAL_TZ)
    return (base + timedelta(hours=hour)).astimezone(timezone.utc)


def evaluate_anomalies() -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        forest = IsolationForestModel(tmp)
        forest.train_and_save()
        rng = np.random.default_rng(99)

        def scenario(n, speed, stop, offset, hours):
            return [(float(speed()), float(stop()), float(offset()), float(hours())) for _ in range(n)]

        normal_X = generate_normal_behaviour(3000, seed=99)
        scenarios = {
            "Normal driving and stops": None,
            "Long stop > 2 h (day)": scenario(200, lambda: rng.uniform(0, 2), lambda: rng.uniform(130, 480),
                                              lambda: abs(rng.normal(0, 40)), lambda: rng.uniform(8, 18)),
            "Night stop 1--2 h": scenario(200, lambda: rng.uniform(0, 2), lambda: rng.uniform(65, 115),
                                          lambda: abs(rng.normal(0, 40)), lambda: rng.uniform(0.5, 4)),
            "Day stop 1--2 h": scenario(200, lambda: rng.uniform(0, 2), lambda: rng.uniform(65, 115),
                                        lambda: abs(rng.normal(0, 40)), lambda: rng.uniform(9, 16)),
            "Deviation > 500 m": scenario(200, lambda: rng.uniform(10, 40), lambda: 0.0,
                                          lambda: rng.uniform(600, 5000), lambda: rng.uniform(6, 20)),
            "Deviation 250--500 m": scenario(200, lambda: rng.uniform(10, 40), lambda: 0.0,
                                             lambda: rng.uniform(260, 490), lambda: rng.uniform(6, 20)),
        }
        rows, result = [], {}
        for name, cases in scenarios.items():
            if cases is None:
                feats = normal_X
                raw = None
            else:
                feats = np.array([behaviour_features(s, st, o, _at(h)) for s, st, o, h in cases])
                raw = cases
            model = forest._load()
            iforest = model.decision_function(feats) < 0
            if raw is None:
                stop_min = np.expm1(feats[:, 1])
                offset = np.expm1(feats[:, 2])
            else:
                stop_min = np.array([c[1] for c in raw])
                offset = np.array([c[2] for c in raw])
            rules = (stop_min > LONG_STOP_MINUTES) | (offset > DEVIATION_M)
            soft = (stop_min >= SOFT_STOP_MINUTES) | (offset >= SOFT_DEVIATION_M)
            hybrid = rules | (soft & iforest)
            r = {"n": int(len(feats)), "rules_pct": float(rules.mean() * 100), "iforest_pct": float(iforest.mean() * 100),
                 "hybrid_pct": float(hybrid.mean() * 100)}
            result[name] = r
            rows.append([name, round(r["rules_pct"], 1), round(r["iforest_pct"], 1), round(r["hybrid_pct"], 1)])
    return result


# --------------------------------------------------------------------------------------------- 5. DBSCAN

HOTSPOTS = [
    ("Timure customs yard", 28.2560, 85.3730, 120),
    ("Landslide zone near Ramche", 28.0200, 85.2150, 70),
    ("Galchhi check-post", 27.8180, 85.2460, 45),
]


def _stop_points(rng: np.random.Generator) -> tuple[list[StopPoint], np.ndarray]:
    points, labels = [], []
    ships = [uuid.UUID(int=i + 1) for i in range(12)]
    t0 = datetime(2026, 7, 1, tzinfo=timezone.utc)
    for h, (_name, lat, lon, n) in enumerate(HOTSPOTS):
        m_lat, m_lon = metres_per_degree(lat)
        for i in range(n):
            ship = ships[i % len(ships)]
            dn, de = rng.normal(0, 35, 2)
            points.append(StopPoint(lat + dn / m_lat, lon + de / m_lon, t0 + timedelta(minutes=2 * i + 300 * h),
                                    ship, ship))
            labels.append(h)
    dense, _ = _densify(CORRIDOR, 200)
    for i in range(150):  # isolated short stops anywhere along the corridor
        lat, lon = dense[rng.integers(len(dense))]
        ship = ships[i % len(ships)]
        points.append(StopPoint(float(lat), float(lon), t0 + timedelta(hours=40, minutes=7 * i), ship, ship))
        labels.append(-1)
    return points, np.array(labels)


def evaluate_dbscan(out: Path) -> dict:
    rng = np.random.default_rng(11)
    points, truth = _stop_points(rng)
    result, rows = {}, []
    for eps in (25, 50, 100, 150, 300, 600):
        clusters = cluster_stops(points, eps_m=eps, min_samples=5)
        matched, errs = 0, []
        for _name, lat, lon, _n in HOTSPOTS:
            d = [haversine_m(lat, lon, c.latitude, c.longitude) for c in clusters]
            if d and min(d) < 200:
                matched += 1
                errs.append(min(d))
        spurious = len(clusters) - matched
        result[str(eps)] = {"clusters": len(clusters), "hotspots_found": matched, "spurious": spurious,
                            "mean_centre_error_m": float(np.mean(errs)) if errs else None}
        rows.append([eps, len(clusters), matched, spurious])
    _write_csv(out / "dbscan_eps.csv", ["eps", "clusters", "found", "spurious"], rows)
    return {"true_hotspots": len(HOTSPOTS), "stop_points": len(points), "noise_points": int((truth == -1).sum()),
            "by_eps_m": result}


# --------------------------------------------------------------------------------------------- main

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--trips", type=int, default=30, help="simulated trips for the EKF evaluation")
    parser.add_argument("--out", type=Path, default=Path("ml_models/evaluation"))
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "ekf": evaluate_ekf(args.trips, args.out),
        "geodesy": evaluate_geodesy(),
        "eta": evaluate_eta(args.out, Path("ml_models/model_eta.metrics.json")),
        "anomaly": evaluate_anomalies(),
        "dbscan": evaluate_dbscan(args.out),
    }
    (args.out / "evaluation.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
