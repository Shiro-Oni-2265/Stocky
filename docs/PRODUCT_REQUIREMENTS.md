# Product Requirements Document (PRD): Stocky

## 1. Product Vision
**Stocky** (*Stocky – AI-Powered Inventory Intelligence & Decision System*) transforms historical sales, current inventory, supplier constraints, and demand signals into actionable purchasing and stock management decisions for SME retailers, convenience stores, grocery stores, supermarkets, and food retailers.

## 2. Core Business Questions Answered
1. **What will customers purchase in the future?** — Multi-horizon (7, 14, 28 days) probabilistic SKU-store demand forecasting (P10, P50, P90).
2. **Which inventory problems are likely to occur?** — Stockout risk, overstock risk, slow-moving/dead stock, batch expiration risk (FEFO), and statistical/ML anomaly detection.
3. **What specific actions should the business take?** — Constrained mathematical optimization for purchasing budgets, what-if scenario planning, policy simulation, draft purchase order generation, and human-in-the-loop execution.

## 3. Target User Personas & RBAC Roles
- **Organization Administrator (`org_admin`)**: Full access, user/role management, org settings, LLM/ERP configuration, PO approval.
- **Store Manager (`store_manager`)**: Store operations, optimization runs, scenario planning, PO approval/rejection, anomaly resolution.
- **Inventory Staff (`inventory_staff`)**: Data imports, inventory counts/movements, draft PO creation, receiving deliveries.
- **Read-Only Analyst (`analyst`)**: Dashboards, forecasts, reports, simulation, read-only Copilot queries (cannot mutate inventory or approve POs).

## 4. Functional Scope (10 Core Modules)
1. **Data Engineering & Management**: CSV/XLSX ingestion, schema validation, duplicate & missing-value handling, idempotent imports, templates, deterministic demo data, M5 loader + synthetic operational overlay.
2. **Demand Forecasting Engine**: Baselines + LightGBM Quantile (P10/P50/P90), cold-start & intermittent fallbacks, stockout-censoring awareness, rolling-origin backtesting, SHAP & MLflow.
3. **Anomaly Detection Engine**: Rule-based, Robust Z/MAD, Isolation Forest, Forecast-residual detectors + synthetic injection benchmark + investigation workflow.
4. **Inventory Intelligence Engine**: Days of cover, turnover, sell-through, safety stock, ROP, inventory position, holding/lost-sales estimates, ABC-XYZ, batch FEFO expiry.
5. **Intelligent Inventory Optimization**: OR-Tools MILP (deterministic + scenario-based stochastic) respecting budget, capacity, MOQ, pack size, supplier constraints + independent post-solver validation.
6. **Inventory Simulation & Digital Twin**: Daily time-stepped replay comparing 5 replenishment policies under identical conditions & reproducible seeds.
7. **Stocky AI Copilot**: 13 structured tools, provider-independent LLM adapter (Ollama, OpenAI-compatible, zero-API deterministic fallback), prompt-injection defense, HITL approval.
8. **Scenario Planning & What-If Analysis**: Interactive parameter shifts + saved side-by-side comparisons.
9. **Purchasing Workflow**: Draft -> Approval -> Ordered -> Partial/Full Receive -> Atomic Inventory & Movement Update with idempotency.
10. **Reporting, Notifications & Optional ERP**: 8 JSON/CSV reports, cooldown-deduplicated notifications, Odoo XML-RPC adapter + mock contract tests.

## 5. Localization & Non-Functional Requirements
- Default UI language: Vietnamese (`vi`) with instant switch to English (`en`).
- Default currency: VND (`Numeric(14, 2)` / `Decimal`), configurable per org.
- Default display timezone: `Asia/Ho_Chi_Minh` (all DB storage in UTC).
- Multi-tenant organization isolation enforced on all APIs, background jobs, and AI tools.
- Core dashboard, forecasting, optimization, simulation, and reporting must operate with zero external LLM API keys.
