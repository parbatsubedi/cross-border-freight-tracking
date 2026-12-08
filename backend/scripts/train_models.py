"""Train and save the ML artifacts used by the tracking pipeline.

    docker compose exec backend python -m scripts.train_models                 # synthetic data only
    docker compose exec backend python -m scripts.train_models --with-history  # + delivered trips from the DB

* ``ml_models/model_eta.json``          XGBoost ETA regressor (+ ``model_eta.metrics.json``)
* ``ml_models/anomaly_iforest.joblib``  Isolation Forest for behavioural anomalies

The running API keeps its loaded model until restarted (uvicorn --reload restarts on code changes only).
"""

import argparse
import asyncio
import json

from app.core.database import AsyncSessionLocal, engine
from app.services.algorithms.anomaly_detector import IsolationForestModel
from app.services.algorithms.eta_predictor import build_history_dataset, train_and_save


async def _history():
    try:
        async with AsyncSessionLocal() as session:
            return await build_history_dataset(session)
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--with-history", action="store_true", help="include delivered shipments' telemetry")
    args = parser.parse_args()

    history = asyncio.run(_history()) if args.with_history else None
    if history is not None:
        print(f"History samples from delivered shipments: {len(history[1])}")
    metrics = train_and_save(history=history)
    print("XGBoost ETA model:")
    print(json.dumps({k: v for k, v in metrics.items() if k != "features"}, indent=2))
    IsolationForestModel().train_and_save()
    print("Isolation Forest saved.")


if __name__ == "__main__":
    main()
