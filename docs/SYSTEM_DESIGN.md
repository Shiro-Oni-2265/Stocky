# System Design: Stocky

## 1. Architectural Style
Stocky follows a **Modular Monolith** architecture inside a single repository with strict boundary separation between domain models, analytical engines (`forecasting`, `anomaly_detection`, `inventory`, `optimization`, `simulation`, `ai_agent`), API transport (`apps/api`), background job workers (`workers`), and presentation (`apps/web`).

## 2. End-to-End Logical Data & Decision Flow

```mermaid
flowchart LR
    DS["Data Sources (CSV / XLSX / M5 / Demo / Odoo ERP)"] --> ING["Data Ingestion & Schema Validator"]
    ING --> DB[("PostgreSQL / SQLite + Versioned Artifacts")]
    DB --> FE["Leakage-Free Feature Pipeline"]
    FE --> FC["Demand Forecasting (Baselines + LightGBM P10/P50/P90)"]
    FE --> AD["Anomaly Detection (Rules / MAD / Isolation Forest / Residual)"]
    DB --> INV["Inventory Intelligence (KPIs / ABC-XYZ / FEFO)"]
    FC --> INV
    INV --> OPT["OR-Tools MILP Optimizer + Independent Validator"]
    FC --> OPT
    OPT --> SIM["Daily Digital Twin Simulator & Scenario Planner"]
    INV --> SIM
    OPT --> PO["Purchasing Workflow (Draft -> Approve -> Receive)"]
    PO --> DB
    DB --> API["FastAPI REST API (/api/v1) + RBAC + Tenant Isolation"]
    API --> COP["Stocky AI Copilot (13 Tools + HITL + Deterministic Fallback)"]
    API --> WEB["Next.js 15 Dashboard (16 Pages, VI/EN, Light/Dark)"]
    COP --> WEB
```

## 3. Module Responsibilities
- `packages/domain`: SQLAlchemy 2.0 ORM models, UTC datetime handling, DB session, Argon2/JWT security, RBAC guards, audit logging.
- `packages/data_pipeline`: CSV/XLSX parsers, Pydantic row validators, SHA-256 idempotency, templates, deterministic demo generator, M5 loader.
- `packages/forecasting`: Strictly causal feature engineering, Naive/Seasonal/MA baselines, LightGBM quantile models, fallbacks, rolling-origin backtesting, SHAP, MLflow registry, PSI/KS drift monitoring.
- `packages/anomaly_detection`: 4 detectors + synthetic benchmark + non-accusatory investigation workflow.
- `packages/inventory`: Exact business formulas, FEFO batch logic, ABC-XYZ segmentation, atomic PO receiving.
- `packages/optimization`: OR-Tools MILP formulation (deterministic + stochastic), independent Decimal/constraint verifier, structured explainability.
- `packages/simulation`: Discrete daily simulator with strict inventory conservation & 5 baseline/ML policies.
- `packages/ai_agent`: Provider-independent adapter (`none` deterministic, `ollama`, `openai`), 13 DB-scoped tools, HITL approval state machine.
- `packages/erp_integration`: Abstract `ERPAdapter`, Odoo XML-RPC client, `MockOdooAdapter`.
- `workers`: Celery + Redis task queue with local background thread fallback for zero-infra local runs.
