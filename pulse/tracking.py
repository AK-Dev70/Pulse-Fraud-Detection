"""Log all tuning runs plus the promoted artifact into a local MLflow store."""

import argparse
import json
import os
from pathlib import Path

from .core import ART, ROOT, Engine, write


def log_runs(folder):
    import warnings

    import mlflow
    from mlflow.tracking import MlflowClient

    warnings.filterwarnings("ignore", category=FutureWarning)
    run_dir = ROOT / "runs"
    run_dir.mkdir(exist_ok=True)
    engine = Engine(folder)
    metrics = json.loads((folder / "metrics.json").read_text())
    assert metrics["version"] == engine.info["version"]
    uri = os.getenv(
        "PULSE_TRACKING_URI", "sqlite:///" + (run_dir / "tracking.db").as_posix()
    )
    mlflow.set_tracking_uri(uri)
    client = MlflowClient()
    name = "Pulse fraud benchmark"
    exp = client.get_experiment_by_name(name)
    eid = (
        exp.experiment_id
        if exp
        else client.create_experiment(
            name, artifact_location=(run_dir / "mlruns").as_uri()
        )
    )
    ids = []
    for r in metrics["candidates"]:
        with mlflow.start_run(
            experiment_id=eid, run_name=f"{r['id']} {r['family']}"
        ) as active:
            mlflow.log_params(r["params"])
            mlflow.set_tags(
                {
                    "family": r["family"],
                    "source_sha256": engine.info["source_sha256"],
                    "bundle": metrics["version"],
                    "split": "chronological",
                }
            )
            mlflow.log_metrics({k: r[k] for k in ["validation_ap", "fit_seconds"]})
            ids.append(active.info.run_id)
            if r["id"] == metrics["chosen"]:
                mlflow.log_metrics({"test_" + k: v for k, v in metrics["test"].items()})
                mlflow.log_param("cutoff", engine.info["threshold"])
                mlflow.log_artifacts(str(folder), artifact_path="bundle")
                registered = "PulseTree"
                if not any(
                    m.name == registered for m in client.search_registered_models()
                ):
                    client.create_registered_model(registered)
                version = client.create_model_version(
                    registered,
                    source=mlflow.get_artifact_uri("bundle"),
                    run_id=active.info.run_id,
                    tags={"digest": engine.info["sha256"]},
                )
                client.set_registered_model_alias(
                    registered, "candidate", version.version
                )
    write(
        run_dir / "tracking.json",
        dict(
            run_ids=ids,
            registry=registered,
            version=version.version,
            bundle=metrics["version"],
        ),
    )
    print(f"Logged {len(ids)} runs and registered {registered} v{version.version}.")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--folder", type=Path, default=ART)
    log_runs(p.parse_args().folder)
