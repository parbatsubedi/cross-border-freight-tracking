"""The report's evaluation script runs end to end and its key results stay within expected bounds."""

import json

from scripts import evaluate


def test_evaluation_script_produces_report_data(tmp_path, monkeypatch):
    monkeypatch.setattr("sys.argv", ["evaluate", "--trips", "3", "--out", str(tmp_path)])
    evaluate.main()
    report = json.loads((tmp_path / "evaluation.json").read_text())
    ekf = report["ekf"]
    assert ekf["ekf"]["rmse_m"] < ekf["raw"]["rmse_m"] / 2  # multipath spikes are removed
    assert ekf["spikes_rejected_pct"] > 95 and ekf["clean_fixes_rejected_pct"] < 1
    assert report["eta"]["synthetic"]["mae_minutes"] < report["eta"]["synthetic"]["baseline_linear_mae_minutes"]
    assert report["dbscan"]["by_eps_m"]["150"]["hotspots_found"] == 3
    assert report["anomaly"]["Long stop > 2 h (day)"]["hybrid_pct"] == 100
    for name in ("ekf_track.csv", "ekf_errors.csv", "eta_breakdown.csv", "eta_scatter.csv", "dbscan_eps.csv"):
        assert (tmp_path / name).stat().st_size > 0
