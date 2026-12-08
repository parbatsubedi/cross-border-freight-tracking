from datetime import datetime, timezone

import pytest

from app.services.algorithms.eta_predictor import EtaPredictor, estimate_avg_grade, is_monsoon_season, train_and_save


@pytest.fixture(scope="module")
def predictor(tmp_path_factory):
    model_dir = tmp_path_factory.mktemp("eta")
    metrics = train_and_save(model_dir, n_samples=6000)
    assert metrics["mae_minutes"] < metrics["baseline_linear_mae_minutes"]
    # Customs and landslide delays are random by design, which caps R^2 at ~0.7 on this data.
    assert metrics["r2"] > 0.6
    return EtaPredictor(model_dir)


def test_customs_and_monsoon_increase_eta(predictor):
    base = dict(remaining_distance_km=80, current_speed_kmh=30, avg_elevation_grade=5)
    dry = predictor.predict_eta_minutes(**base, is_monsoon_season=False, customs_clearance_pending_flag=False)
    customs = predictor.predict_eta_minutes(**base, is_monsoon_season=False, customs_clearance_pending_flag=True)
    monsoon = predictor.predict_eta_minutes(**base, is_monsoon_season=True, customs_clearance_pending_flag=False)
    assert customs.eta_minutes > dry.eta_minutes + 120
    assert monsoon.eta_minutes > dry.eta_minutes
    assert 90 < dry.eta_minutes < 360


def test_returns_timestamp(predictor):
    now = datetime(2026, 12, 8, 6, 0, tzinfo=timezone.utc)
    p = predictor.predict_eta_minutes(50, 25, 4, False, False, now=now)
    assert p.predicted_eta > now


def test_helpers():
    assert is_monsoon_season(datetime(2026, 7, 15))
    assert not is_monsoon_season(datetime(2026, 12, 8))
    assert estimate_avg_grade(None, 80) == 4.0
    assert estimate_avg_grade(2650, 10) == 13.0
