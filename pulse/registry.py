"""Stage locally and switch versions atomically on restart. No remote publishing."""

import argparse
import json
import os
import re
import shutil
import tempfile
from pathlib import Path

import numpy as np

from .core import ART, ROOT, Engine, build

REG = ROOT / "runs" / "registry"


def check(folder):
    eng = Engine(folder)
    data = json.loads((folder / "metrics.json").read_text())
    ref = json.loads((folder / "profile.json").read_text())
    sim = json.loads((folder / "simulation.json").read_text())
    if not (
        len(ref) == 32
        and len(sim) == 600
        and data["version"] == eng.info["version"]
        and re.fullmatch("[a-f0-9]{12}", data["version"])
    ):
        raise ValueError("Invalid bundle.")
    t = data["test"]
    if t["average_precision"] < 0.5 or t["precision"] < 0.5 or t["recall"] < 0.5:
        raise ValueError("Candidate failed the local demonstration quality gates.")
    x = build(sim[::9])
    np.testing.assert_allclose(eng.predict(x), eng.predict(x, True)[0], atol=2e-5)
    return eng


def active():
    p = REG / "ACTIVE"
    if os.getenv("PULSE_ARTIFACTS") or not p.is_file():
        return ART
    version = p.read_text().strip()
    if not re.fullmatch("[a-f0-9]{12}", version):
        raise ValueError("Invalid active version")
    return REG / version


def select(folder):
    REG.mkdir(parents=True, exist_ok=True)
    eng = check(folder)
    v = eng.info["version"]
    dest = REG / v
    if not dest.exists():
        with tempfile.TemporaryDirectory(dir=REG) as tmp:
            stage = Path(tmp) / "copy"
            stage.mkdir()
            for name in [
                "model.json",
                "metrics.json",
                "simulation.json",
                "profile.json",
                eng.info["file"],
            ]:
                shutil.copyfile(folder / name, stage / name)
            check(stage)
            stage.rename(dest)
    check(dest)
    with tempfile.NamedTemporaryFile(mode="w", dir=REG, delete=False) as fp:
        fp.write(v)
    os.replace(fp.name, REG / "ACTIVE")
    print(f"Local version {v} selected. Restart the server.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    select(parser.parse_args().folder)
