"""Generate an Evidently drift report and independently validate TreeSHAP."""

import os

os.environ["DO_NOT_TRACK"] = "1"
import numpy as np
import pandas as pd

from .core import ART, INPUT, NAMES, ROOT, Engine, build, write
from .train import dataset, split


def audit(folder=ART):
    import shap
    from evidently import Report
    from evidently.presets import DataDriftPreset

    out = ROOT / "runs"
    out.mkdir(exist_ok=True)
    eng = Engine(folder)
    train, _, _, test = split(dataset())
    frames = [pd.DataFrame(build(s[INPUT]), columns=NAMES) for s in (train, test)]
    # Pinned SHAP needs a compatible native booster parser.
    xx = frames[1].iloc[:64].to_numpy()
    scores, contrib = eng.predict(xx, True)
    raw = shap.TreeExplainer(eng.model)(xx)
    values = raw.values
    if values.ndim == 3:
        values = values[:, :, 1]
    a, b = eng.info["calibration"]
    err = float(np.abs(values * a - contrib[:, :-1]).max())
    if err > 1e-4:
        raise ValueError("External and native SHAP disagree.")
    result = Report(
        [DataDriftPreset(method="psi", threshold=0.2, include_tests=False)]
    ).run(reference_data=frames[0], current_data=frames[1])
    result.save_html(str(out / "evidently.html"))
    report = result.dict()
    write(out / "evidently.json", report)
    write(
        out / "audit.json",
        dict(
            version=eng.info["version"],
            rows_checked=len(scores),
            max_abs_error=err,
            metrics=report["metrics"][:1],
        ),
    )
    print((out / "audit.json").read_text())


if __name__ == "__main__":
    audit()
