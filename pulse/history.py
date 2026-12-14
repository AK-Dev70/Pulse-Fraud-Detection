"""Inspect the local MLflow tracking database without a separate UI server."""

import os

import mlflow
from mlflow.tracking import MlflowClient

from .core import ROOT


def main():
    uri = os.getenv(
        "PULSE_TRACKING_URI", "sqlite:///" + (ROOT / "runs" / "tracking.db").as_posix()
    )
    mlflow.set_tracking_uri(uri)
    client = MlflowClient()
    exp = client.get_experiment_by_name("Pulse fraud benchmark")
    if not exp:
        raise SystemExit("Log a bundle with python -m pulse.tracking first.")
    runs = client.search_runs(
        [exp.experiment_id], order_by=["metrics.validation_ap DESC"]
    )
    print("Run ID                            Model                     Validation AP")
    for run in runs:
        print(
            f"{run.info.run_id}  {run.data.tags['family']:<25} {run.data.metrics['validation_ap']:.5f}"
        )
    candidate = client.get_model_version_by_alias("PulseTree", "candidate")
    print("Candidate version", candidate.version, "from run", candidate.run_id)


if __name__ == "__main__":
    main()
