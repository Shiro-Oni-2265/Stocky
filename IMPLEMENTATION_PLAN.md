# Stocky Implementation Plan

| Phase | Scope | Key Acceptance Criteria |
|---|---|---|
| Phase 0 | Repo init, env, architecture & ADRs | Git repo, Python 3.11 venv with pinned packages importing cleanly, `PRODUCT_REQUIREMENTS.md`, `SYSTEM_DESIGN.md`, `AGENTS.md`, `PROJECT_STATUS.md`, ADRs |
| Phase 1 | Foundation (DB, Alembic, Auth, Docker, CI, Shells) | All 30+ normalized tables migrated via Alembic; Argon2+JWT+RBAC tests pass; `/health` & `/metrics` live; Next.js 15 shell compiles |
| Phase 2 | Data Pipeline & Retail Domain | CSV/XLSX import with row validation & SHA-256 idempotency; deterministic demo dataset (`seed=42`); CRUD + tenant isolation tests pass |
| Phase 3 | Demand Forecasting Engine | Leakage-free features; Naive/Seasonal/MA + LightGBM P10/P50/P90; cold-start/intermittent fallbacks; rolling-origin backtest; MLflow + SHAP; ML tests pass |
| Phase 4 | Inventory Intelligence & Anomaly Detection | Inventory KPIs, FEFO expiry, ABC-XYZ; 4 anomaly detectors + synthetic precision/recall benchmark; workflow transitions pass tests |
| Phase 5 | Optimization & Digital Twin Simulation | OR-Tools MILP (deterministic + stochastic) + independent validator; 5-policy discrete simulator + what-if scenarios; constraint & conservation tests pass |
| Phase 6 | Purchasing Workflow | Draft PO -> Approval -> Ordered -> Partial/Full Receive with `idempotency_key`; inventory & movement updates atomic; RBAC enforced |
| Phase 7 | Stocky AI Copilot | 13 real DB-scoped tools, Ollama/OpenAI/Deterministic providers, prompt-injection defense, HITL draft PO approval, SSE streaming; agent tests pass |
| Phase 8 | MLOps, Reporting, Notifications & Odoo ERP | PSI/KS drift + delayed eval; 8 JSON/CSV reports; cooldown notifications; Odoo XML-RPC adapter + mock contract tests pass |
| Phase 9 | 16-Page Enterprise Frontend | All 16 pages wired to real backend, Vietnamese default + English, VND default, Light/Dark mode, `tsc`, `eslint`, `next build` pass |
| Phase 10 | Benchmarks, E2E, Screenshots, Docs & Final Report | Real JSON benchmarks saved in `experiments/`, Playwright E2E + real screenshots in `docs/screenshots/`, all 19 docs + README complete |
