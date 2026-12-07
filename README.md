# Predictive Maintenance AI — Industrial Asset Health, Conformal ML & CMMS Platform

[![CI](https://github.com/Prasunnandi/predictive-maintenance-ai/actions/workflows/ci.yml/badge.svg)](https://github.com/Prasunnandi/predictive-maintenance-ai/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-cyan.svg)](LICENSE)
[![Python](https://img.shields.io/badge/Python-v3.11+-3776ab.svg)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-v0.110+-009688.svg)](https://fastapi.tiangolo.com/)
[![React](https://img.shields.io/badge/React-v18.x-blue.svg)](https://react.dev/)
[![Docker](https://img.shields.io/badge/Docker-Ready-2496ED.svg)](https://www.docker.com/)

Predictive Maintenance AI is an industrial IoT asset health, prognostics, and safety-gated CMMS operations platform. It combines conformalized `scikit-learn` Remaining Useful Life (RUL) forecasting trained on real **NASA C-MAPSS (FD001/FD002)**, **UCI AI4I 2020**, and **NASA IMS Bearing** datasets with Hilbert-envelope vibration diagnostics, SQLite-persisted work-order gating (`WAPPR` → `APPR`), edge MQTT dead-letter handling, Prometheus/OpenTelemetry observability, and an **AssetOpsBench-compatible MCP server**.

---

## System Dashboard

![Predictive Maintenance Dashboard](docs/screenshots/dashboard.png)

---

## Core Capabilities

### 1. Real Benchmark ML & Signal Processing
- **NASA C-MAPSS FD001 Conformal RUL Engine (`backend/app/ml_engine.py`):** Trained on 20,631 cycles across 100 engines using strict **5-fold Engine-Level `GroupKFold`** (zero window leakage) and evaluated on 100 unseen test engines (`test_FD001.txt` / `RUL_FD001.txt`), achieving **12.05 cycles test RMSE**, **8.68 cycles MAE**, **233.19 NASA asymmetric score**, **7/100 late predictions (>20 cycles)**, and **81.0% empirical `[p10, p90]` conformal coverage** alongside held-out permutation feature importances.
- **Multi-Regime Operating Clustering (FD002):** `KMeans(n_clusters=6)` trained on 53,759 multi-condition turbofan cycles (`train_FD002.txt`) for regime-normalized Z-score sensor residuals.
- **UCI AI4I 2020 Industrial Failure Classifier:** `HistGradientBoostingClassifier` validated across 10,000 milling machine rows (**0.976 CV ROC-AUC**) with `TWF`, `HDF`, `PWF`, and `OSF` failure-mode heuristics.
- **Calibrated Fleet Scoring & Sensor-Fault Isolation (`backend/app/prognostics.py`):** Per-asset-class baselines (CNC spindle, gas turbine, hydraulic pump, compressor, induction motor), bidirectional lubrication starvation detection, smooth monotonic RUL decay, stuck-at-constant & cross-channel consistency + `IsolationForest` outlier isolation (`SENSOR_FAULT_SUSPECTED`).
- **Hilbert Envelope FFT & Order Tracking (`backend/app/prognostics.py` & `backend/src/signals/fftAnalyzer.js`):** Bandpass-filtered Hilbert demodulation and Cooley-Tukey Radix-2 FFT isolating carrier-modulated bearing defects (`BPFO`, `BPFI`, `BSF`, `FTF`, `1X`, `2X`) under ISO 10816 severity thresholds.

### 2. Persistent CMMS, Edge Telemetry, Security & MLOps
- **SQLite WAL Persistence & Sliding-Window Cache (`backend/app/storage.py`):** Persists assets, telemetry streams, time-bucketed minute aggregates, Maximo-compatible CMMS work orders (`wonum`, `siteid`, `wopriority`, `worktype`, `WAPPR`/`APPR`/`COMP`), model registry, and immutable audit logs (optional `REDIS_URL` sliding-window cache).
- **MQTT Edge Ingestion & Dead-Letter Queue:** Parses `plant/{site}/{asset_id}/telemetry`, detects sequence gaps, and routes malformed frames to `telemetry_dlq`.
- **RBAC, JWT, HMAC & `AOB_READONLY=1` Safety Gate (`backend/app/security.py`):** Enforces policy-gated `WAPPR` → `APPR` transitions (blocking `agent` accounts from self-approving flagged or Priority-1 work orders), supports HMAC payload signatures (`X-Telemetry-Signature`), and blocks mutations in `AOB_READONLY=1` audit mode.
- **Cost Optimizer, Survival Analytics & Observability (`backend/app/observability.py`):** Expected-cost maintenance window optimizer ($E[\text{Cost}(t)]$), Kaplan-Meier 100-engine survival curves, technician closeout feedback tracking (`CONFIRMED_FAULT`, `FALSE_ALARM`, `SENSOR_CALIBRATION`), OpenTelemetry `X-Trace-Id`, PSI drift monitoring, and Prometheus `/metrics`.
- **AssetOpsBench-Compatible Stdio MCP Server (`backend/mcp_server.py`):** Exposes `list_assets`, `get_asset`, `predict_rul`, `predict_cmapss_rul`, `analyze_fft`, `optimize_maintenance`, `list_work_orders`, `get_model_metrics`, and `AOB_READONLY`-aware `create_work_order`.

---

## API Reference

| Endpoint | Method | Description |
| :--- | :--- | :--- |
| `/health` | `GET` | Service status, model version, storage mode, and `AOB_READONLY` state |
| `/metrics` | `GET` | Prometheus exposition metrics (request counts, p95 latency, drift PSI, DLQ) |
| `/api/v1/observability/summary` | `GET` | Latency percentiles, drift PSI, immutable audit logs, and model registry |
| `/api/v1/auth/token` | `POST` | Issue JWT bearer token for `operator`, `reliability_engineer`, `agent`, or `admin` |
| `/api/v1/telemetry/summary` | `GET` | Fleet health counts, average RUL, and CMMS closeout precision KPIs |
| `/api/v1/assets` & `/api/v1/assets/{id}` | `GET` | List assets or inspect a single asset & time-bucketed aggregates (`/aggregates`) |
| `/api/v1/predict` | `POST` | Asset-class calibrated RUL prediction, sensor-fault isolation, and review flags |
| `/api/v1/predict/cmapss` | `POST` | Trained C-MAPSS GroupKFold prediction with conformal `[p10, p90]` bounds |
| `/api/v1/predict/ai4i` | `POST` | UCI AI4I 2020 industrial failure probability and failure-mode diagnosis |
| `/api/v1/regimes/normalize` | `POST` | FD002 6-cluster operating-regime normalization |
| `/api/v1/model/metrics` | `GET` | C-MAPSS CV/held-out metrics, NASA score, permutation importances, AI4I, and IMS stats |
| `/api/v1/optimize/maintenance` | `POST` | Expected-cost optimal maintenance dispatch window optimizer |
| `/api/v1/analytics/survival` | `GET` | Kaplan-Meier fleet survival curve and NASA IMS bearing summary |
| `/api/v1/datasets/cmapss` | `GET` | Sample C-MAPSS FD001 unit degradation telemetry |
| `/api/v1/signals/fft` | `POST` | FFT + bandpass Hilbert envelope spectrum + ISO 10816 bearing diagnostics |
| `/api/v1/telemetry/ingest` & `/mqtt` | `POST` | Persisted telemetry ingestion (optional HMAC) and MQTT frame parsing / DLQ |
| `/api/v1/telemetry/stream/{asset_id}` | `GET` | Real-time Server-Sent Events (SSE) telemetry stream (plus `/ws/telemetry/{id}`) |
| `/api/v1/workorders` & `/{wonum}/approve` / `/close` | `GET`/`POST` | Cooldown-deduplicated `WAPPR` creation, RBAC `APPR` gate, and feedback closeout |

---

## Quickstart & Testing

### Local Development
```bash
# 1. Backend
pip install -r backend/requirements.txt
uvicorn app.main:app --app-dir backend --reload --port 8000

# 2. Frontend (separate terminal)
cd frontend
npm install
npm run dev
```

### Run the MCP Server (Stdio JSON-RPC 2.0)
```bash
python backend/mcp_server.py
```

### Automated Test Suites
```bash
# Python real-benchmark ML (C-MAPSS FD001/002, AI4I 2020, NASA IMS), API, SQLite, MQTT, RBAC, SSE & MCP tests
python -m unittest discover -s backend/tests -v

# Node.js Hilbert Envelope FFT & RulEstimator unit tests
npm --prefix backend test

# Frontend API parity & production Vite build
npm --prefix frontend test
npm --prefix frontend run build
```

### Docker Compose
```bash
docker-compose up --build
```
- Web Application: `http://localhost:3004`
- FastAPI Swagger UI: `http://localhost:8000/docs`

---

## License
This project is licensed under the MIT License.
