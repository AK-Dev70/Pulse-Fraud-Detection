import json
import shutil
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pytest
from fastapi.testclient import TestClient

from pulse import registry
from pulse import service as s
from pulse.api import app
from pulse.core import ART, NAMES, Engine, build, drift, profile, sigmoid


@pytest.fixture()
def api(tmp_path, monkeypatch):
    monkeypatch.setenv("PULSE_STATE", str(tmp_path / "state"))
    monkeypatch.setenv("PULSE_DEMO", "0")
    monkeypatch.setenv("PULSE_ARTIFACTS", str(ART))
    s.model.cache_clear()
    s.bank.cache_clear()
    with TestClient(app) as c:
        yield c


def test_bundle():
    eng = registry.check(ART)
    data = json.loads((ART / "metrics.json").read_text())
    assert data["version"] == eng.info["version"]
    train, val, cal, test = data["splits"]
    assert (
        train["end"] < val["start"]
        and val["end"] < cal["start"]
        and cal["end"] < test["start"]
    )
    assert sum(x["rows"] for x in data["splits"]) + data["removed"] == data["raw_rows"]
    t = data["test"]
    assert t["fp"] + t["tn"] + t["fn"] + t["tp"] == test["rows"]
    assert t["fn"] + t["tp"] == test["fraud"]
    assert t["alerts"] == t["tp"] + t["fp"]
    assert len(data["candidates"]) == 8
    assert (
        max(
            (d for d in data["candidates"] if d["family"] in ("LightGBM", "XGBoost")),
            key=lambda d: d["validation_ap"],
        )["id"]
        == data["chosen"]
    )


def test_contract():
    raw = np.zeros((2, 30))
    raw[1, 0] = 86400
    x = build(raw)
    assert x.shape == (2, len(NAMES))
    np.testing.assert_allclose(x[0], x[1])
    assert x[0, -1] == 1
    with pytest.raises(ValueError):
        build(np.full((1, 30), np.nan))


def test_checksum(tmp_path):
    shutil.copytree(ART, tmp_path / "bad")
    name = json.loads((ART / "model.json").read_text())["file"]
    (tmp_path / "bad" / name).write_bytes(b"error")
    with pytest.raises(ValueError):
        Engine(tmp_path / "bad")


def test_promotion(tmp_path, monkeypatch):
    monkeypatch.setattr(registry, "REG", tmp_path / "registry")
    monkeypatch.delenv("PULSE_ARTIFACTS", raising=False)
    registry.select(ART)
    assert registry.active().name == Engine().info["version"]


def test_api_score_and_shap(api):
    for idx in [3, 519]:
        x = api.get(f"/api/example/{idx}").json()
        out = api.post("/api/score", json=x).raise_for_status().json()
        assert out["flagged"] == (idx == 519)
        assert len(out["factors"]) == 32
        np.testing.assert_allclose(
            sigmoid(out["base"] + sum(f["impact"] for f in out["factors"])),
            out["score"],
        )
    assert len(api.get("/api/events").json()) == 2
    assert api.get("/health").json()["ok"]


@pytest.mark.parametrize(
    "change",
    [
        dict(amount=-1),
        dict(components=[1] * 27),
        dict(time=-1),
        dict(id="=INJECTION"),
        dict(Class=1),
        dict(amount="99"),
    ],
)
def test_reject_invalid(api, change):
    d = s.sample(0).model_dump()
    assert api.post("/api/score", json=d | change).status_code == 422
    assert s.recent() == []


def test_concurrent_duplicate(api):
    tx = s.sample(519)
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: s.score(tx), range(12)))
    assert len({row["seq"] for row in results}) == len(s.recent()) == 1
    tx.amount += 1
    assert api.post("/api/score", json=tx.model_dump()).status_code == 409


def test_batch_and_predict_are_stateless(api):
    batch = [s.sample(i).model_dump() for i in (3, 519)]
    single = api.post("/api/predict", json=batch[0]).json()
    results = api.post("/api/batch", json=batch).json()
    assert single["score"] == results[0]["score"] and results[1]["flagged"]
    assert api.post("/api/batch", json=[]).status_code == 422
    assert s.recent() == []


def test_review(api):
    row = api.post("/api/simulate?stress=true").json()
    path = "/api/events/" + row["id"]
    for action in ["confirmed", "pending", "dismissed"]:
        assert api.patch(path, json={"outcome": action}).json()["state"] == action
    assert api.get("/api/events").json()[0]["state"] == "dismissed"
    clear = s.score(s.sample(3))
    assert (
        api.patch("/api/events/" + clear["id"], json={"outcome": "pending"}).status_code
        == 409
    )
    assert (
        api.patch("/api/events/missing", json={"outcome": "pending"}).status_code == 404
    )


def test_drift():
    x = np.random.default_rng(2).normal(size=(1000, 32))
    ref = profile(x)
    assert drift(x, ref)[0]["psi"] == 0
    x[:, 1] += 4
    assert drift(x, ref)[0]["feature"] == "V2" and drift(x, ref)[0]["psi"] > 0.2


def test_demo(api):
    s.seed()
    s.seed()
    assert len(s.recent()) == 120
    assert len(api.get("/api/drift").json()["features"]) == 32
    assert api.get("/api/example/600").status_code == 404
    assert api.get("/api/events?limit=1001").status_code == 422


def test_cross_site(api):
    assert (
        api.post(
            "/api/simulate", headers={"Origin": "https://invalid.example"}
        ).status_code
        == 403
    )


def test_preview():
    text = (ART.parent / "docs" / "index.html").read_text(encoding="utf8")
    assert "window.PREVIEW=" in text and "<script src=" not in text
    assert Engine().info["version"] in text
