"""Train and save the ML artifacts used by the tracking pipeline.

    docker compose exec backend python -m scripts.train_models

* ``ml_models/model_eta.json``          XGBoost ETA regressor (+ ``model_eta.metrics.json``)
* ``ml_models/anomaly_iforest.joblib``  Isolation Forest for behavioural anomalies
"""

import json

from app.services.algorithms.anomaly_detector import IsolationForestModel
from app.services.algorithms.eta_predictor import train_and_save


def main() -> None:
    metrics = train_and_save()
    print("XGBoost ETA model:")
    print(json.dumps({k: v for k, v in metrics.items() if k != "features"}, indent=2))
    IsolationForestModel().train_and_save()
    print("Isolation Forest saved.")


if __name__ == "__main__":
    main()
