"""Regenerate a complete model bundle from the public benchmark, in time order."""

import argparse
import json
import shutil
import time
import urllib.request

import numpy as np
import pandas as pd
from lightgbm import LGBMClassifier
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score,
    confusion_matrix,
    precision_recall_curve,
    roc_auc_score,
)
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from xgboost import XGBClassifier

from .core import (
    ART,
    INPUT,
    NAMES,
    ROOT,
    Engine,
    build,
    drift,
    profile,
    sha,
    sigmoid,
    write,
)

URL = "https://storage.googleapis.com/download.tensorflow.org/data/creditcard.csv"
DIGEST = "76274b691b16a6c49d3f159c883398e03ccd6d1ee12d9d8ee38f4b4b98551a89"
SEED = 71


def dataset():
    folder = ROOT / "data"
    folder.mkdir(exist_ok=True)
    path = folder / "creditcard.csv"
    if not path.exists():
        part = path.with_suffix(".part")
        print("Downloading 151 MB benchmark...", flush=True)
        with urllib.request.urlopen(URL, timeout=180) as src, part.open("wb") as dst:
            shutil.copyfileobj(src, dst)
        if sha(part) != DIGEST:
            raise ValueError("Unexpected source hash")
        part.replace(path)
    if sha(path) != DIGEST:
        raise ValueError("Expected original creditcard.csv. Check data provenance.")
    df = pd.read_csv(path)
    assert list(df) == INPUT + ["Class"] and len(df) == 284807 and df.Class.sum() == 492
    if df.isna().any().any() or not set(df.Class.unique()) == {0, 1}:
        raise ValueError("Unexpected data quality")
    return (
        df.sort_values("Time", kind="stable")
        .drop_duplicates(subset=INPUT)
        .reset_index(drop=True)
    )


def split(df):
    seconds = df.Time.to_numpy()
    bounds = (
        [0]
        + [
            int(np.searchsorted(seconds, seconds[int(len(df) * p)]))
            for p in [0.6, 0.7, 0.8]
        ]
        + [len(df)]
    )
    return [df.iloc[i:j] for i, j in zip(bounds, bounds[1:])]


def candidates():
    yield (
        "Logistic regression",
        {"C": 0.5, "class_weight": "balanced"},
        make_pipeline(
            StandardScaler(),
            LogisticRegression(
                C=0.5, max_iter=600, class_weight="balanced", random_state=SEED
            ),
        ),
    )
    yield (
        "Random forest",
        {"trees": 100, "depth": 14, "class_weight": "balanced_subsample"},
        RandomForestClassifier(
            n_estimators=100,
            max_depth=14,
            min_samples_leaf=2,
            class_weight="balanced_subsample",
            random_state=SEED,
            n_jobs=3,
        ),
    )
    for depth, w in [(3, 12), (4, 25), (5, 5)]:
        p = dict(
            n_estimators=150,
            max_depth=depth,
            learning_rate=0.075,
            scale_pos_weight=w,
            subsample=0.85,
            colsample_bytree=0.9,
            reg_lambda=3,
            random_state=SEED,
            n_jobs=3,
        )
        yield "XGBoost", p, XGBClassifier(**p, tree_method="hist", eval_metric="aucpr")
    for depth, w in [(4, 12), (5, 25), (6, 5)]:
        p = dict(
            n_estimators=150,
            max_depth=depth,
            num_leaves=2**depth - 1,
            min_child_samples=40,
            learning_rate=0.045,
            scale_pos_weight=w,
            colsample_bytree=0.9,
            reg_lambda=4,
            random_state=SEED,
            n_jobs=3,
        )
        yield (
            "LightGBM",
            p,
            LGBMClassifier(**p, verbosity=-1, deterministic=True, force_col_wise=True),
        )


def threshold(y, scores):
    p, r, t = precision_recall_curve(y, scores)
    f = 2 * p * r / (p + r + 1e-12)
    return float(t[np.argmax(f[:-1])])


def measures(y, s, t):
    tn, fp, fn, tp = map(int, confusion_matrix(y, s >= t, labels=[0, 1]).ravel())
    return dict(
        average_precision=float(average_precision_score(y, s)),
        roc_auc=float(roc_auc_score(y, s)),
        precision=tp / max(1, tp + fp),
        recall=tp / max(1, tp + fn),
        f1=2 * tp / max(1, 2 * tp + fp + fn),
        false_positive_rate=fp / max(1, fp + tn),
        tp=tp,
        fp=fp,
        tn=tn,
        fn=fn,
        alerts=tp + fp,
    )


def margin(model, family, x):
    if family == "XGBoost":
        return model.predict(x, output_margin=True)
    return model.booster_.predict(x, raw_score=True, num_threads=2)


def simulate(train, folder):
    # Parametric samples only. No original transaction vectors are distributed.
    rng = np.random.default_rng(SEED)
    bank = []
    for label, n in [(0, 500), (1, 100)]:
        v = train.loc[train.Class == label, INPUT].to_numpy().copy()
        v[:, -1] = np.log1p(v[:, -1])
        z = rng.multivariate_normal(
            v[:, 1:].mean(0), np.cov(v[:, 1:], rowvar=False), size=n
        )
        vals = np.column_stack((rng.integers(0, 172792, size=n), z))
        vals[:, -1] = np.expm1(np.clip(vals[:, -1], 0, 9)).round(2)
        bank.extend(vals.round(5).tolist())
    write(folder / "simulation.json", bank)


def train(folder):
    df = dataset()
    parts = split(df)
    folder.mkdir(parents=True, exist_ok=True)
    ranges = [
        dict(
            name=k,
            rows=len(d),
            fraud=int(d.Class.sum()),
            start=int(d.Time.min()),
            end=int(d.Time.max()),
        )
        for k, d in zip(["Train", "Select", "Calibrate", "Test"], parts)
    ]
    print(ranges, flush=True)
    (x, y), (xv, yv), (xc, yc), (xt, yt) = [
        (build(d[INPUT]), d.Class.to_numpy()) for d in parts
    ]
    board = []
    best = -1
    for i, (name, params, estimator) in enumerate(candidates(), 1):
        start = time.perf_counter()
        estimator.fit(x, y)
        boosted = name in ["LightGBM", "XGBoost"]
        s = (
            margin(estimator, name, xv)
            if boosted
            else estimator.predict_proba(xv)[:, 1]
        )
        ap = float(average_precision_score(yv, s))
        row = dict(
            id=i,
            family=name,
            params=params,
            validation_ap=ap,
            fit_seconds=round(time.perf_counter() - start, 3),
        )
        board.append(row)
        print(name, i, ap, flush=True)
        if boosted and ap > best:
            best, champ, family, chosen = ap, estimator, name, i
    mc = margin(champ, family, xc)
    cal = LogisticRegression(C=1.0, max_iter=500).fit(mc.reshape(-1, 1), yc)
    a, b = float(cal.coef_[0, 0]), float(cal.intercept_[0])
    cutoff = threshold(yc, sigmoid(mc.astype(float) * a + b))
    file = "booster.txt" if family == "LightGBM" else "booster.ubj"
    if family == "LightGBM":
        champ.booster_.save_model(str(folder / file))
    else:
        champ.get_booster().save_model(str(folder / file))
    h = sha(folder / file)
    info = dict(
        file=file,
        sha256=h,
        features=NAMES,
        family=family,
        chosen=chosen,
        threshold=cutoff,
        calibration=[a, b],
        source_sha256=DIGEST,
    )
    import hashlib

    info["version"] = hashlib.sha256(
        json.dumps(info, sort_keys=True).encode()
    ).hexdigest()[:12]
    write(folder / "model.json", info)
    engine = Engine(folder)
    scores = engine.predict(xt)
    stats = measures(yt, scores, cutoff)
    checks, shap = engine.predict(xt[:80], True)
    np.testing.assert_allclose(checks, scores[:80], atol=2e-5)
    timings = []
    for xi in xt[:500]:
        now = time.perf_counter_ns()
        engine.predict(xi[None, :], True)
        timings.append((time.perf_counter_ns() - now) / 1e6)
    ref = profile(x)
    write(folder / "profile.json", ref)
    simulate(parts[0], folder)
    # Aggregate confusion counts only, for exploring the held-out operating curve.
    curve = [
        dict(threshold=t, **measures(yt, scores, t))
        for t in sorted(set([cutoff] + [i / 100 for i in range(1, 100)]))
    ]
    result = dict(
        version=info["version"],
        raw_rows=284807,
        removed=284807 - len(df),
        splits=ranges,
        candidates=board,
        chosen=chosen,
        test=stats,
        latency_ms={
            "p50": float(np.median(timings)),
            "p95": float(np.percentile(timings, 95)),
            "n": len(timings),
        },
        drift=drift(xt, ref),
        curve=curve,
    )
    write(folder / "metrics.json", result)
    print(info["version"], cutoff, stats, result["latency_ms"], flush=True)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--output", type=type(ROOT), default=ROOT / "runs" / "candidate"
    )
    parser.add_argument("--track", action="store_true")
    args = parser.parse_args()
    if args.output.resolve() == ART.resolve():
        parser.error("Choose a staging directory. Publish via pulse.registry.")
    train(args.output)
    if args.track:
        from .tracking import log_runs

        log_runs(args.output)
