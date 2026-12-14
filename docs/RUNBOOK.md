# Pulse runbook

## 1. Start and stop

Run `python launch.py` with 64-bit Python 3.12 from the extracted project. On Windows, double-click **Start Pulse.cmd**. The installer creates a .venv in the project and installs the serving dependencies. When the server is ready it opens [the dashboard](http://127.0.0.1:8766). Stop the terminal with Ctrl+C. Use `python launch.py --install-only` for setup without starting a server.

The app binds to loopback. The local database at `runs/local/events.db` contains event IDs, scores, feature vectors, explanations and analyst outcomes. Close the server before backing up or moving its state directory. Keep this directory private. No real customer records are needed.

| Variable | Effect |
| --- | --- |
| PULSE_PORT | Choose the Python launcher port. Default 8766 |
| PULSE_NO_BROWSER | Set to 1 to disable opening a browser |
| PULSE_DEMO | Set to 0 to skip initial seeding of 120 demo events |
| PULSE_STATE | Use another SQLite state directory |
| PULSE_ARTIFACTS | Override the active model folder with a trusted local bundle |
| PULSE_BROKER | Kafka bootstrap address. Default 127.0.0.1:9092 |
| PULSE_TRACKING_URI | MLflow tracking URI. Default is a local SQLite file |

## 2. Send an event

Visit [the API explorer](http://127.0.0.1:8766/docs) while the app runs. In a second PowerShell window, from the project root, try the example below.

```powershell
$uri = "http://127.0.0.1:8766/api/score"
$body = Get-Content -Raw .\examples\high_risk.json
$result = Invoke-RestMethod -Uri $uri -Method Post -ContentType "application/json" -Body $body
$result | Select-Object id, score, flagged, state, ms, version
$result.factors | Select-Object -First 6
```

The sample should be flagged with a score near 0.995. Repeat the same command to retrieve the existing journal entry. A changed input with the same ID returns HTTP 409. Use a fresh ID for new inputs.

| Method | Path | Contract |
| --- | --- | --- |
| GET | /health | Version and availability |
| GET | /api/model | Frozen metadata, benchmark and threshold curve |
| GET | /api/example/3 or /api/example/519 | Synthetic request with new ID |
| POST | /api/predict | Single stateless explanation |
| POST | /api/score | Persist an event and return a decision |
| POST | /api/batch | Stateless list of 1–500 events, up to 2 MB |
| POST | /api/simulate?stress=true | Add a high-scoring synthetic case |
| GET | /api/events?limit=200 | Latest events, maximum 1,000 |
| PATCH | /api/events/{id} | Send an outcome of pending, dismissed or confirmed in a JSON object |
| GET | /api/drift | Current version's recent drift summary |

A request has `id`, `time`, `amount` and exactly 28 numbers in `components`. Pass anonymized feature values in the original order. See [routine](../examples/routine.json) and [high risk](../examples/high_risk.json). Extra keys, invalid IDs, non-numeric inputs and out-of-range values fail validation.

The dashboard and its CSV operate on the latest 200 events. Older cases remain in SQLite. Confirming or dismissing a flag records a practice decision, including an audit entry. A record can be reopened. Repeating an ID preserves the original version and decision. Reviews do not retrain the model.

## 3. Docker and Kafka

Stop any local service using port 8766. With Docker Compose installed, start the app and optionally the stream.

```bash
docker compose up --build -d --wait web
docker compose --profile stream up -d --wait broker worker
docker compose --profile stream exec worker python -m pulse.stream produce --count 100 --interval 0.5
docker compose --profile stream logs --tail 20 worker
docker compose --profile stream exec worker python kafka_smoke.py
docker compose --profile stream down
```

The first command suffices for the web app. The named volume keeps the container journal separate from the laptop journal. The broker is isolated on the Compose network. It creates all three single-partition topics before the worker starts. Its messages are ephemeral. The optional smoke check deliberately sends a duplicate and a malformed event. It expects two decision acknowledgments with one stored sequence and an error-topic entry.

For an existing private local Kafka broker, create `pulse.transactions`, `pulse.decisions` and `pulse.invalid` with one partition each and replication factor one. From the same activated environment as the server, start `python -m pulse.stream consume` in a second terminal. In a third terminal run `python -m pulse.stream produce --count 100`. Leave the dashboard stream paused to view external events. It polls the API while open.

The consumer validates an input, writes the SQLite event, publishes the decision and commits the input offset after the broker acknowledges output. Invalid messages produce a topic offset and reason without raw data. At-least-once delivery permits duplicate output messages. Downstream consumers should deduplicate by event ID. A single local database and broker are suitable for this demonstration. They are not a high-availability infrastructure.

## 4. Reproduce the machine learning pipeline

These steps are optional. Run in PowerShell at the project root. Python 3.12, internet access and several GB of free space are recommended for full training. Using a separate environment keeps the normal launcher lightweight.

```powershell
py -3.12 -m venv .ml
.ml\Scripts\python.exe -m pip install -r requirements-ml.txt
.ml\Scripts\python.exe -m pulse.train --track
.ml\Scripts\python.exe -m pulse.history
.ml\Scripts\python.exe -m pulse.audit
```

On Linux, create the environment with `python3.12 -m venv .ml` and use `.ml/bin/python` in place of `.ml\Scripts\python.exe`. The trainer checks the first download by SHA-256. For manual acquisition, place the exact [source CSV](https://storage.googleapis.com/download.tensorflow.org/data/creditcard.csv) under `data/creditcard.csv`. Do not change its contents or encoding.

The trainer writes `runs/candidate`. The tracking step logs eight runs and registers a bundle under the local MLflow name PulseTree with a candidate alias. Its custom artifacts are used by Pulse's Engine. Inspect the runs with `python -m pulse.history` or the local files under `runs/mlruns`. To populate MLflow from the supplied results without retraining, run `python -m pulse.tracking` from the ML environment. Each call logs a fresh set of runs.

The audit compares the bundled model against the external SHAP package and builds `runs/evidently.html` and JSON reports. To audit a new candidate before selecting it, set `$env:PULSE_ARTIFACTS="runs/candidate"` in PowerShell for the audit, then remove that variable with `Remove-Item Env:PULSE_ARTIFACTS`.

## 5. Select a model or roll back

Use the ML environment. Stop the API and consumer before changing versions.

```powershell
.ml\Scripts\python.exe -m pulse.registry runs/candidate
.ml\Scripts\python.exe -m uvicorn pulse.api:app --host 127.0.0.1 --port 8766
```

The selector validates the booster checksum, feature contract, model version, scoring consistency and demonstration gates of 0.50 each for average precision, precision and recall. It copies the bundle to `runs/registry/<version>` and atomically updates the ACTIVE pointer. This changes the local service on restart, without changing the committed model. For an XGBoost winner, use the ML environment for serving. The launcher and base container include only the LightGBM runtime. Roll back with `python -m pulse.registry artifacts` in the ML environment, then restart.

## 6. Tests and publication

In a fresh activated Python 3.12 environment, run the following from the project directory.

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
python -m pip check
python -m pip install playwright
python -m playwright install chromium
python tests/browser_smoke.py
```

The optional browser test uses port 8718 and a temporary state directory. Pass `--capture` to regenerate the screenshots. Run `python -m pulse.preview` to rebuild the standalone preview from the active model. It creates a temporary synthetic journal and reads no personal transaction history.

The checks workflow tests Linux and Windows and builds a Docker container when triggered on GitHub. Pushes and manual runs also verify the Kafka pipeline. The separate Pages workflow is manual only. After approval, use the repository's GitHub Actions Pages source and run **Publish offline preview** to publish the self-contained HTML only. The live API requires a Python or Docker host. Keep it local unless authentication, encrypted transport, access controls, logging policies and operational monitoring have been designed and reviewed.
