"""Single feature contract for training, streaming and request scoring."""

import hashlib
import json
import os
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
ART = Path(os.getenv("PULSE_ARTIFACTS", ROOT / "artifacts"))
V = [f"V{i}" for i in range(1, 29)]
INPUT = ["Time", *V, "Amount"]
NAMES = [*V, "log_amount", "phase_sin", "phase_cos", "zero_amount"]


def build(x):
    x = np.asarray(x, dtype=float)
    if (
        x.ndim != 2
        or x.shape[1] != 30
        or not np.isfinite(x).all()
        or (x[:, [0, -1]] < 0).any()
    ):
        raise ValueError(
            "Expected 30 finite columns, with nonnegative Time and Amount."
        )
    angle = 2 * np.pi * (x[:, 0] % 86400) / 86400
    return np.column_stack(
        [x[:, 1:-1], np.log1p(x[:, -1]), np.sin(angle), np.cos(angle), x[:, -1] == 0]
    ).astype("float32")


def write(path, data):
    path.write_text(
        json.dumps(data, indent=2, allow_nan=False, default=lambda x: x.item()) + "\n",
        encoding="utf8",
    )


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def sigmoid(margin):
    return 1 / (1 + np.exp(-np.clip(margin, -50, 50)))


def histogram(x, edges):
    return np.histogram(x, [-np.inf, *edges, np.inf])[0]


def profile(x):
    stats = {}
    for col, name in zip(x.T, NAMES):
        cuts = np.unique(np.quantile(col, np.arange(1, 10) / 10)).tolist()
        if len(np.unique(col)) == 2:
            cuts = [float((col.min() + col.max()) / 2)]
        stats[name] = {"cuts": cuts, "counts": histogram(col, cuts).tolist()}
    return stats


def drift(x, ref):
    def freq(a):
        return (a + 0.5) / (a.sum() + len(a) * 0.5)

    result = []
    for col, name in zip(x.T, NAMES):
        p = freq(np.array(ref[name]["counts"]))
        q = freq(histogram(col, ref[name]["cuts"]))
        score = float(np.sum((q - p) * np.log(q / p)))
        result.append(
            {
                "feature": name,
                "psi": round(score, 4),
                "reference": p.tolist(),
                "current": q.tolist(),
            }
        )
    return sorted(result, key=lambda d: -d["psi"])


class Engine:
    def __init__(self, folder=ART):
        self.folder = folder
        self.info = json.loads((folder / "model.json").read_text())
        path = folder / self.info["file"]
        if sha(path) != self.info["sha256"] or self.info["features"] != NAMES:
            raise ValueError("Model checksum or feature contract mismatch.")
        self.lgb = self.info["family"] == "LightGBM"
        if self.lgb:
            import lightgbm

            self.model = lightgbm.Booster(model_file=str(path))
        else:
            import xgboost as xgb

            self.model = xgb.Booster()
            self.model.load_model(str(path))
            self.model.set_param({"nthread": 1})

    def predict(self, x, explain=False):
        if self.lgb:
            raw = self.model.predict(
                x, raw_score=not explain, pred_contrib=explain, num_threads=1
            )
        else:
            import xgboost as xgb

            raw = self.model.predict(
                xgb.DMatrix(x, nthread=1),
                output_margin=not explain,
                pred_contribs=explain,
            )
        a, b = self.info["calibration"]
        if explain:
            contrib = np.asarray(raw, dtype=float) * a
            contrib[:, -1] += b
            return sigmoid(contrib.sum(axis=1)), contrib
        return sigmoid(np.asarray(raw, dtype=float) * a + b)
