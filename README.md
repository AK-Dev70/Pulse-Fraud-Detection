# Pulse · Real-Time Fraud Detection

A local transaction monitoring application for investigating suspicious transactions. Pulse combines a trained LightGBM classifier, TreeSHAP explanations, a review queue and an optional Kafka pipeline. It ships with a working model and an interactive offline preview.

[Try the interactive dashboard](https://ak-dev70.github.io/Pulse-Fraud-Detection/) · [Download the full project](https://github.com/AK-Dev70/Pulse-Fraud-Detection/archive/refs/heads/main.zip) · [View automated checks](https://github.com/AK-Dev70/Pulse-Fraud-Detection/actions/workflows/checks.yml)

The online dashboard replays pre-scored synthetic events in your browser. For live inference, run the included model locally.

**Project owner** · [Aniket Kumar Shaw](https://www.linkedin.com/in/aniket-kumar-shaw07/)

![Pulse monitor showing a flagged synthetic transaction and contributing features](docs/monitor.png)

## The decision

A fraud analyst has two competing priorities. Missing fraudulent transactions leaves risk undetected. Flagging too many legitimate transactions wastes review time. Pulse ranks events by their model scores, sends high-scoring cases to review and makes the cost of changing the cutoff visible on a historical test period.

The dashboard simulates events using synthetic numeric inputs. The model benchmark uses a separate historical dataset. This educational project does not process payments or make binding financial decisions.

## Run in minutes

- **Offline tour** — Open [docs/index.html](docs/index.html) from the extracted project. Explore pre-scored scenarios, review actions, filters, CSV export, drift and the threshold simulator.
- **Live inference on Windows** — Install 64-bit Python 3.12, then double-click **Start Pulse.cmd**. The first launch installs packages. No model download is required.
- **Python 3.12 terminal** — Run `python launch.py` and visit [the dashboard](http://127.0.0.1:8766). [API documentation](http://127.0.0.1:8766/docs) is available while the server runs.
- **Docker** — Run `docker compose up --build web`. For the optional streaming configuration, use the [runbook](docs/RUNBOOK.md).

Use **Inject high risk** to inspect a case. Review the contributions and record an analyst decision. Switch to **Model lab** to move the threshold against a fixed holdout. The slider cannot change the running model.

## Reproducible results

The [source data](https://www.kaggle.com/datasets/mlg-ulb/creditcardfraud) contains 284,807 rows, including 492 labeled frauds. Pulse removed 1,081 duplicate input vectors, sorted by elapsed seconds and kept equal timestamps in one partition. No test rows were used in fitting, model selection, calibration or cutoff choice.

| Period | Transactions | Labeled frauds | Purpose |
| --- | ---: | ---: | --- |
| Train | 170,235 | 342 | Fit estimators and reference distributions |
| Select | 28,372 | 24 | Compare eight configurations by average precision |
| Calibrate | 28,373 | 33 | Fit sigmoid calibration and select the F1 cutoff |
| Test | 56,746 | 74 | Evaluate the frozen model |

**Holdout at the 66.03% cutoff**

| Result | Value |
| --- | ---: |
| Fraud detected | 50 of 74 |
| Missed fraud | 24 |
| False alerts | 3 |
| Correctly cleared | 56,669 |
| Precision | 94.34% |
| Recall | 67.57% |
| F1 | 0.7874 |
| Average precision, non-interpolated PR summary | 0.7578 |
| ROC AUC | 0.9725 |
| False-positive rate | 0.0053% |
| Warm scoring with TreeSHAP, p50 / p95 | 0.99 / 1.78 ms |

The latency measurement covers 500 single-row calls on a Linux CPU. It excludes HTTP, Kafka, database writes and browser rendering. The figures describe one historical period. The small number of positive labels limits precision estimates and generalization.

![Model lab showing the threshold experiment and model comparison](docs/benchmark.png)

## Architecture

```mermaid
flowchart TD
  A[Verified benchmark] --> B[Deduplicate and split by time]
  B --> C[Train and tune eight runs]
  C --> D[Calibrate and evaluate]
  D --> E[MLflow and local versioning]
  E --> F[Trained model bundle]
  G[Local simulator or REST] --> H[Validate and transform]
  I[Kafka producer] --> J[Scoring consumer]
  J --> H
  J --> K[Invalid message topic]
  H --> L[Score and explain]
  F --> L
  L --> M[SQLite event journal]
  M --> N[Review queue and live drift]
  M --> O[Kafka decisions for stream events]
  D --> P[Evidently drift report]
```

- **Training** compares logistic regression and random forest reference models with tuned XGBoost and LightGBM models. Boosted trees are eligible for serving because both support native TreeSHAP. The winning configuration was LightGBM run 8, which also had the highest validation average precision overall.
- **Inference** shares feature transformations across the API, training code and Kafka consumer. A calibrated margin gives the displayed score. A complete decomposition in log-odds is returned by the API.
- **Monitoring** compares populations using fixed training bins. A separate Evidently audit checks drift and the SHAP library independently checks native contributions.
- **Operations** include checksum validation, a local version selector, MLflow experiment and model registration, automated tests, a Docker image, CI and a manually triggered static preview workflow.

## Explore the project

| File | What to inspect |
| --- | --- |
| [START_HERE.txt](START_HERE.txt) | Windows setup and guided walkthrough |
| [Runbook](docs/RUNBOOK.md) | API calls, Docker, Kafka, training, testing and rollback |
| [Model card](docs/MODEL_CARD.md) | Data, feature engineering, limitations and evaluation |
| [Metrics](artifacts/metrics.json) | All eight runs, cutoff scenarios and holdout counts |
| [Evidently](reports/evidently.json) · [SHAP check](reports/audit.json) | Measured drift and local explanation validation |
| [MLflow receipt](reports/tracking.json) · [Kafka test](reports/kafka.json) | Run identifiers and message handling results |
| [Tests](tests/test_pulse.py) | Automated contract, scoring and state tests |

Public redistribution should exclude the source CSV, databases, credentials and experiment directories. Use a local, trusted environment. The prototype has no user authentication, payment integration or production access controls.
