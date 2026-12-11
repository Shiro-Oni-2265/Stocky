<div align="center">

<img src="https://img.shields.io/badge/Stocky-AI%20Inventory%20Intelligence-059669?style=for-the-badge&logo=elasticstack&logoColor=white" alt="Stocky Banner" />

# Stocky — AI-Powered Inventory Intelligence & Decision System

**Predict demand. Optimize inventory. Make smarter decisions.**

**Language:** **English** | [🇻🇳 Tiếng Việt](README.vi.md)

[![Python 3.11](https://img.shields.io/badge/Python-3.11-3776AB?style=flat-square&logo=python&logoColor=white)](pyproject.toml)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115-009688?style=flat-square&logo=fastapi&logoColor=white)](apps/api/main.py)
[![Next.js 15](https://img.shields.io/badge/Next.js-15-000000?style=flat-square&logo=nextdotjs&logoColor=white)](apps/web/package.json)
[![LightGBM](https://img.shields.io/badge/ML-LightGBM%20Quantile-059669?style=flat-square)](packages/forecasting/lgbm_model.py)
[![OR-Tools](https://img.shields.io/badge/Optimization-Google%20OR--Tools%20MILP-4285F4?style=flat-square)](packages/optimization/formulation.py)
[![PostgreSQL 16](https://img.shields.io/badge/PostgreSQL-16-4169E1?style=flat-square&logo=postgresql&logoColor=white)](docker-compose.yml)
[![Redis & Celery](https://img.shields.io/badge/Workers-Celery%20%2B%20Redis%207-DC382D?style=flat-square&logo=redis&logoColor=white)](workers/celery_app.py)
[![Docker Compose](https://img.shields.io/badge/Docker-Compose%20Ready-2496ED?style=flat-square&logo=docker&logoColor=white)](docker-compose.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-emerald?style=flat-square)](LICENSE)

[Architecture](#system-architecture) • [Screenshots](#product-screenshots) • [Quick Start](#quick-start) • [Evaluation](#measured-evaluation-results) • [Evidence Matrix](#capability-to-evidence-matrix) • [Documentation](#documentation-index)

</div>

---

**Stocky** is an end-to-end, modular retail inventory intelligence & decision platform built for convenience stores, grocery chains, and SME retailers. It unifies **Predictive AI**, **Prescriptive Mathematical Optimization**, a **Discrete-Event Digital Twin Simulator**, and a **Tool-Grounded AI Copilot with Human-in-the-Loop (HITL) Approval** inside a multi-tenant, RBAC-enforced architecture.

## Core Business Questions Answered
1. **What will customers purchase in the future?** — Multi-horizon (`7d`, `14d`, `28d`) **LightGBM Quantile Forecasting** (`P10`, `P50`, `P90`) with zero temporal leakage and explicit cold-start, intermittent-demand, and out-of-distribution fallbacks.
2. **Which inventory problems are likely to occur?** — Real-time **Stockout Risk**, **Overstock / Dead-Stock Detection**, **FEFO Batch Expiration Risk**, and multi-strategy **Anomaly Detection** (`IQR Rules`, `Robust MAD Z-Score`, `Isolation Forest`, `Forecast Residuals`).
3. **What specific actions should the business take?** — Constrained **Google OR-Tools MILP** purchasing plans independently verified with exact `Decimal` arithmetic, interactive **What-If Scenario Planning**, **5-Policy Simulation**, and atomic **Purchase Order** execution (`Draft → Approval → Ordered → Partial/Full Receive`).

---

## Key Platform Capabilities (10 Integrated Modules)

| Domain | Capabilities |
|---|---|
| **Data Engineering** | `.csv` / `.xlsx` upload, Pydantic row validation, SHA-256 idempotent imports, downloadable templates, deterministic demo generator (`seed=42`), and M5-schema pipeline verification script (`scripts/run_m5_benchmark.py`, official loader ready when Kaggle CSVs provided) |
| **Demand Forecasting** | Causal lag/rolling/calendar/promo features, `Last-Value Naive`, `Seasonal Naive (7d)`, `Moving Average (14d)`, `Croston SBA` & `TSB` intermittent baselines, `LightGBM Quantile (P10/P50/P90)` + Split-CQR calibration + Optuna tuning, `WRMSSE`, SHAP explainability, MLflow tracking, PSI/KS drift monitoring |
| **Anomaly & Intelligence** | Days of cover (with explicit zero-demand handling), safety stock, ROP, ABC-XYZ segmentation, FEFO batch waste projection, 4 anomaly detectors + acknowledge/investigate/resolve workflow |
| **OR-Tools Optimization** | Deterministic (`P50`) & stochastic (`P10/P50/P90`) MILP under budget, warehouse capacity, MOQ, pack-size multiples, and shelf-life constraints + independent `Decimal` constraint validator |
| **Digital Twin & Scenarios** | Daily discrete-event FEFO simulator comparing 5 replenishment policies (`fixed_threshold`, `historical_avg`, `seasonal_naive_rop`, `stocky_ml_rop`, `stocky_ml_opt`) + saved What-If scenarios |
| **Purchasing Workflow** | Supplier-grouped draft POs, RBAC approval (`org_admin` / `store_manager`), partial deliveries, `idempotency_key` duplicate receipt guard, atomic stock & movement ledger updates |
| **Stocky AI Copilot** | 13 Pydantic/RBAC/tenant-scoped tools, prompt-injection isolation (`<untrusted_data>`), HITL confirmation for PO creation, SSE streaming, Ollama / OpenAI-compatible / zero-API `DeterministicFallbackProvider` |
| **Enterprise UI & ERP** | 16 Next.js 15 pages (`VI` default + `EN`, `VND`/`USD`, `Asia/Ho_Chi_Minh`, Light/Dark modes), 8 JSON/CSV reports, cooldown-deduped alerts, optional Odoo XML-RPC adapter + `MockOdooAdapter` |

---

## Product Screenshots

> Captured via live Playwright runs against the running FastAPI + Next.js stack (`tests/e2e/e2e_workflow_and_screenshots.mjs`).

<table>
  <tr>
    <td width="50%"><strong>Sign In & Quick Demo Access</strong><br><img src="docs/screenshots/01_login.png" alt="Login" /></td>
    <td width="50%"><strong>Executive Dashboard (Real DB KPIs)</strong><br><img src="docs/screenshots/02_dashboard.png" alt="Executive Dashboard" /></td>
  </tr>
  <tr>
    <td width="50%"><strong>Inventory Intelligence (ABC-XYZ & FEFO)</strong><br><img src="docs/screenshots/03_inventory.png" alt="Inventory" /></td>
    <td width="50%"><strong>Demand Forecasting (P10–P90 Quantiles)</strong><br><img src="docs/screenshots/04_forecasting.png" alt="Forecasting" /></td>
  </tr>
  <tr>
    <td width="50%"><strong>Anomaly Detection Center</strong><br><img src="docs/screenshots/05_anomalies.png" alt="Anomaly Center" /></td>
    <td width="50%"><strong>Purchasing Optimization (OR-Tools MILP)</strong><br><img src="docs/screenshots/06_purchasing_optimization.png" alt="Purchasing Optimization" /></td>
  </tr>
  <tr>
    <td width="50%"><strong>Purchase Orders (Approve & Receive)</strong><br><img src="docs/screenshots/07_purchase_orders.png" alt="Purchase Orders" /></td>
    <td width="50%"><strong>Digital Twin Simulator (5 Policies)</strong><br><img src="docs/screenshots/08_simulator.png" alt="Digital Twin Simulator" /></td>
  </tr>
  <tr>
    <td colspan="2" align="center"><strong>Stocky AI Copilot (Tool-Grounded + HITL Approval)</strong><br><img src="docs/screenshots/09_copilot.png" alt="AI Copilot" width="75%" /></td>
  </tr>
</table>

---

## System Architecture

```mermaid
flowchart LR
    DS["CSV / XLSX / Demo / M5 / Odoo ERP"] --> ING["Ingestion & Pydantic Validator"]
    ING --> DB[("PostgreSQL 16 / SQLite + Alembic")]
    DB --> FE["Leakage-Free Feature Pipeline"]
    FE --> FC["LightGBM Quantile (P10/P50/P90) + Baselines"]
    FE --> AD["Anomaly Detection (MAD / IQR / IsoForest / Residual)"]
    DB --> INV["Inventory Intelligence (KPIs / ABC-XYZ / FEFO)"]
    FC --> INV
    INV --> OPT["OR-Tools MILP + Independent Decimal Verifier"]
    FC --> OPT
    OPT --> SIM["Daily Digital Twin Simulator (5 Policies)"]
    OPT --> PO["Purchasing Workflow (Draft -> Approve -> Receive)"]
    PO --> DB
    DB --> API["FastAPI REST (/api/v1) + RBAC + Tenant Isolation"]
    API --> COP["Stocky AI Copilot (13 Tools + HITL + Deterministic Fallback)"]
    API --> WEB["Next.js 15 Enterprise UI (16 Pages, VI/EN, Light/Dark)"]
```

---

## Technology Stack & Justifications
- **Backend & API:** Python 3.11, FastAPI, Pydantic v2, SQLAlchemy 2.0, Alembic, Argon2 (`argon2-cffi`), PyJWT, Prometheus metrics — *strict schema validation, typed REST contracts, `Numeric(14, 2)` / `Decimal` monetary precision, and ACID transaction safety.*
- **Database & Workers:** PostgreSQL 16 (production/Docker) + SQLite WAL (`PRAGMA foreign_keys=ON` for zero-setup local dev/CI), Redis 7 + Celery 5.4 with local background thread fallback.
- **ML & MLOps:** LightGBM (`objective="quantile"`), scikit-learn, SHAP, MLflow, SciPy, NumPy/Pandas — *fast CPU training/inference, probabilistic intervals, and experiment tracking.*
- **Optimization & Simulation:** Google OR-Tools (`CBC` MILP) + custom discrete daily FEFO simulator.
- **AI Copilot:** Provider-independent adapter (`Ollama`, `OpenAI-compatible`, and zero-API `DeterministicFallbackProvider`) over 13 Pydantic/RBAC-validated tools.
- **Frontend:** Next.js 15 App Router, React 19, TypeScript, Tailwind CSS, TanStack Query, Recharts, Lucide Icons (`vi` default + `en`, `VND`, `Asia/Ho_Chi_Minh`, Light & Dark modes).

---

## Quick Start

### Option A: Docker Compose (Verified Multi-Container Stack)
Starts **PostgreSQL 16**, **Redis 7**, **FastAPI**, **Celery Worker**, and **Next.js 15**:
```powershell
Copy-Item .env.example .env
docker compose up --build -d

# Seed demo organization, 36 SKUs, 180d history, LightGBM model, and initial OR-Tools plan
docker compose exec api python scripts/seed_demo.py

# Optional MLflow UI profile (http://localhost:5000)
docker compose --profile mlflow up -d
```
- **Web App:** `http://localhost:3000/login` (Click **Truy cập nhanh Demo / Quick Demo Access**, or sign in with `admin@stocky.demo` / `StockyDemo123!`)
- **Swagger API Docs:** `http://localhost:8010/api/v1/docs` (default host ports `5435` for PostgreSQL and `8010` for API, configurable via `POSTGRES_HOST_PORT` and `API_HOST_PORT`)

### Option B: Local Development (Windows PowerShell 5.1)
```powershell
C:\Users\Giang\AppData\Local\Programs\Python\Python311\python.exe -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-lock.txt
.venv\Scripts\python.exe -m pip install --no-deps -e ".[dev]"
Copy-Item .env.example .env
.venv\Scripts\python.exe -m alembic upgrade head
.venv\Scripts\python.exe scripts/seed_demo.py

# Terminal 1: FastAPI backend
.venv\Scripts\python.exe -m uvicorn apps.api.main:app --reload --port 8000

# Terminal 2: Next.js frontend
cd apps/web; npm install; npm run dev
```

---

## Dataset Strategy & M5 Instructions
- **Demo Profile (Zero credentials):** Deterministic synthetic retail generator (`seed=42`) creating 2 stores, 5 categories, 4 suppliers, 36 SKUs (steady, weekend-seasonal, promo, intermittent, cold-start, dead stock, perishable FEFO), and 180 days of daily history (`is_synthetic=True`).
- **Benchmark Profile (Official M5):** Stocky preserves authentic historical M5 sales/prices/calendar when placed in `datasets/m5/` (see [`datasets/README.md`](datasets/README.md)) and tags synthetic operational overlays explicitly via [`packages/data_pipeline/synthetic_ops.py`](packages/data_pipeline/synthetic_ops.py).

---

## Measured Evaluation Results

Latest tuned ML evaluation (Packages C–D verification, 2026-12-11): [`experiments/ml_remediation_results.json`](experiments/ml_remediation_results.json) (fixed synthetic dataset ending `2026-12-08`, `seed=42`, `--tune` Optuna 8 trials, Split-CQR calibration). Full methodology, baselines, ablations, and limitations are in [`docs/MODEL_EVALUATION.md`](docs/MODEL_EVALUATION.md).

| Horizon | LightGBM + CQR MAE | Seasonal Naive MAE | 80% Interval Coverage | WRMSSE |
|---|---:|---:|---:|---:|
| **7d** | **3.6222** | 4.3907 | 0.7879 | 1.0471 |
| **14d** | **3.0314** | 4.4075 | **0.8479** | **0.6529** |
| **28d** | **3.0007** | 4.3314 | 0.7871 | **0.6495** |

- **M5-Schema Verification ([`experiments/m5_benchmark_results.json`](experiments/m5_benchmark_results.json)):** `m5_official_files_present: false` (`is_synthetic: true`, M5-schema synthetic verification dataset when Kaggle CSVs are absent) — `WRMSSE: 0.8384`, `MAE: 2.2308`, `80% Coverage: 0.8036`.
- **Fair Symmetric Constrained Simulation ([`experiments/simulation_benchmark_results.json`](experiments/simulation_benchmark_results.json)):** Across 3 random seeds in the `45M VND` regime with symmetric capacity/budget clipping, `stocky_ml_rop` achieved `stockout_rate: 0.0438`, `fill_rate: 0.9522`, `gross_profit: 142,504,037.57`, while `stocky_ml_opt` achieved `stockout_rate: 0.0578`, `fill_rate: 0.8427`, `gross_profit: 142,015,492.69` (also includes tight `5M VND` budget comparison).
- **Automated Verification (2026-12-11):** `pytest -q` (**165 passed, 0 failed, 0 skipped**, including live Docker PostgreSQL 16 `:5435` row-lock concurrency test), `ruff check .` (0 errors), Vitest `npm test` (6 passed), `tsc` & ESLint (0 errors), Next.js `npm run build` (19 routes), Playwright E2E `E2E_PASS` (9 fresh screenshots in `docs/screenshots/`).

> **Transparency Note:** Model promotion uses validation metrics only. These synthetic benchmark results do not establish real retailer performance, and the 28-day rolling test windows overlap. Prior simulation savings and optimizer/API latency figures in `experiments/` predate the correctness remediation and should be interpreted as historical runs. See [`docs/REMEDIATION_REPORT.md`](docs/REMEDIATION_REPORT.md) for full details.

---

## Security & Known Limitations
- **Security Controls:** Argon2id password hashing, stateless JWT Bearer auth, 4-role RBAC (`org_admin`, `store_manager`, `inventory_staff`, `analyst`), server-side `organization_id` tenant isolation, demo auth blocked in production (`APP_ENV=production`), sliding-window rate limiting, audit logging, and AI Copilot prompt-injection defense + HITL PO approval.
- **Known Limitations:**
  - Demo and simulation benchmarks use deterministic synthetic retail data (`seed=42`), not live POS feeds.
  - The 5-service Docker Compose stack (`postgres`, `redis`, `api`, `worker`, `web`) has been built, migrated to PostgreSQL 16, seeded, and verified healthy locally; production cloud deployment is out of scope.
  - Odoo XML-RPC integration (`OdooXMLRPCAdapter`) is verified against `MockOdooAdapter` contract tests without a live external Odoo instance.

---

## Capability-to-Evidence Matrix

| Claimed Capability | Source Implementation | Automated Test / Benchmark Evidence |
|---|---|---|
| Leakage-free LightGBM Quantile Forecasting | `packages/forecasting/features.py`, `lgbm_model.py`, `fallbacks.py` | `tests/ml/test_forecasting.py`, `experiments/ml_remediation_results.json` |
| Rolling-origin Backtest, Ablation, SHAP & MLflow | `packages/forecasting/backtest.py`, `registry.py` | `scripts/run_ml_benchmark.py`, `docs/MODEL_EVALUATION.md` |
| 4-Method Anomaly Detection & Synthetic Eval | `packages/anomaly_detection/detectors.py`, `benchmark.py` | `tests/unit/test_inventory_and_anomalies.py`, `experiments/anomaly_benchmark_results.json` |
| Inventory KPIs, ABC-XYZ & FEFO Expiry | `packages/inventory/analytics.py` | `tests/unit/test_inventory_and_anomalies.py` |
| OR-Tools MILP + Independent Decimal Validator | `packages/optimization/formulation.py`, `validator.py` | `tests/optimization/test_optimizer.py`, `experiments/perf_benchmark_results.json` |
| Daily Digital Twin Simulator (5 Policies) | `packages/simulation/simulator.py`, `policies.py`, `comparator.py` | `tests/simulation/test_simulator.py`, `experiments/simulation_benchmark_results.json` |
| Atomic Purchasing Workflow & Idempotency | `packages/inventory/purchasing.py`, `apps/api/routers/purchase_orders.py` | `tests/integration/test_purchase_orders.py` |
| Tool-Grounded AI Copilot + HITL + Prompt-Injection Guard | `packages/ai_agent/tools.py`, `providers.py`, `orchestrator.py` | `tests/agent/test_copilot.py` |
| Multi-Tenant Isolation, RBAC & CSV/XLSX Ingestion | `packages/domain/security.py`, `packages/data_pipeline/importer.py` | `tests/integration/test_auth_and_health.py`, `test_domain_and_isolation.py` |
| 16-Page Enterprise UI (VI/EN, Light/Dark) | `apps/web/src/app/*` | `tests/e2e/e2e_workflow_and_screenshots.mjs`, `docs/screenshots/*.png` |

---

## Documentation Index

- **Architecture & ADRs:** [`docs/SYSTEM_DESIGN.md`](docs/SYSTEM_DESIGN.md) • [`docs/DATABASE_DESIGN.md`](docs/DATABASE_DESIGN.md) • [`docs/PRODUCT_REQUIREMENTS.md`](docs/PRODUCT_REQUIREMENTS.md) • [`docs/adr/`](docs/adr/ADR-001-modular-monolith.md)
- **ML & Data:** [`docs/ML_METHODOLOGY.md`](docs/ML_METHODOLOGY.md) • [`docs/FEATURE_ENGINEERING.md`](docs/FEATURE_ENGINEERING.md) • [`docs/MODEL_CARD.md`](docs/MODEL_CARD.md) • [`docs/MODEL_EVALUATION.md`](docs/MODEL_EVALUATION.md) • [`docs/DATA_PIPELINE.md`](docs/DATA_PIPELINE.md) • [`docs/DATASET_PROVENANCE.md`](docs/DATASET_PROVENANCE.md)
- **Optimization, Simulation & Copilot:** [`docs/OPTIMIZATION_FORMULATION.md`](docs/OPTIMIZATION_FORMULATION.md) • [`docs/SIMULATION_ASSUMPTIONS.md`](docs/SIMULATION_ASSUMPTIONS.md) • [`docs/AI_AGENT_DESIGN.md`](docs/AI_AGENT_DESIGN.md)
- **Operations & Portfolio:** [`docs/API_GUIDE.md`](docs/API_GUIDE.md) • [`docs/SECURITY.md`](docs/SECURITY.md) • [`docs/TESTING.md`](docs/TESTING.md) • [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) • [`docs/DEMO_SCRIPT.md`](docs/DEMO_SCRIPT.md) • [`docs/TECHNICAL_INTERVIEW_GUIDE.md`](docs/TECHNICAL_INTERVIEW_GUIDE.md)

---

## Portfolio Summary

### 3 Truthful Resume Bullets
- Engineered **Stocky**, a modular full-stack retail inventory intelligence platform (`FastAPI`, `SQLAlchemy 2.0`, `Next.js 15`, `PostgreSQL 16`, `Celery/Redis`) with multi-tenant RBAC isolation, idempotent CSV/XLSX ingestion, and a 16-page localized dashboard.
- Built a leakage-free multi-horizon **LightGBM Quantile (`P10/P50/P90`)** forecasting pipeline with cold-start/intermittent fallbacks, MLflow versioning, and PSI/KS drift monitoring, reducing held-out 14-day MAE by **31.22%** (`3.0314` vs `4.4075`) over Seasonal Naive on a 36-SKU, 180-day benchmark.
- Formulated a **Google OR-Tools MILP** purchasing optimizer (budget, warehouse capacity, MOQ, pack-size, stochastic demand) backed by an independent `Decimal` constraint validator, a 5-policy **Digital Twin** simulator, and a **13-tool AI Copilot** with HITL approval and zero-API deterministic fallback.

### Key Engineering Challenges Solved
1. **Preventing subtle ML temporal leakage across 28 horizons:** Solved by computing every lag/rolling feature inside per-origin subsets (`sales_date <= origin_date`) and verifying invariance under extreme future-label mutations.
2. **Preventing floating-point budget violations in MILP:** Solved by combining integer pack-size variables in OR-Tools CBC with an independent `Decimal` constraint validator that rejects invalid plans without changing the returned orders.
3. **Fair policy simulation under budget constraints:** Identified and separated capital-starved (`5M VND`) vs working-capital-matched (`45M VND`) simulation regimes so trade-offs between fill rate, waste, and budget adherence are reported transparently.

### Roadmap for Real-World Pilot Deployment
1. Run pilot ingestion on 90–180 days of real POS + stockout logs from a partner store into PostgreSQL 16 via Docker Compose.
2. Calibrate holding-cost rates and shortage margin weights with store buyers and validate live Odoo XML-RPC sync against a staging Odoo instance.
3. Monitor delayed ground-truth forecast error weekly via `/models` before enabling automated scheduled retraining.

---

## License
MIT License — see [`LICENSE`](LICENSE).
