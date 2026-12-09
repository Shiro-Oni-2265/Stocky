# AGENTS.md — Persistent Engineering Context for Stocky

## 1. Mission & Identity
Stocky is an AI-Powered Inventory Intelligence & Decision System combining:
- **Predictive AI**: Leakage-free LightGBM Quantile Forecasting (P10/P50/P90) + baselines + explicit cold-start/intermittent fallbacks.
- **Prescriptive Analytics**: Google OR-Tools MILP constrained purchasing optimization with independent post-solver validation.
- **Digital Twin Simulation**: Daily discrete-event simulation with FEFO batch expiration comparing 5 replenishment policies.
- **Agentic AI**: Tool-calling Stocky AI Copilot with prompt-injection resistance, HITL approval for PO creation, and a zero-API deterministic fallback.

## 2. Environment & Shell Rules (Windows PowerShell 5.1)
- Always use `;` instead of `&&` when chaining PowerShell commands.
- Always invoke Python explicitly via `.venv\Scripts\python.exe` (Python 3.11.9).
- Local dev DB defaults to SQLite (`sqlite:///./stocky_dev.db`) with `PRAGMA foreign_keys=ON`. Production/Docker uses PostgreSQL 16 + Alembic.

## 3. Non-Negotiable Engineering Rules
1. **Never fabricate metrics, benchmarks, or UI data.** All dashboard KPIs, forecasts, anomalies, optimization plans, simulations, and reports must come from real backend computations and DB state.
2. **Exact financial arithmetic**: Use `Decimal` / `Numeric(14, 2)` for all money fields (prices, costs, budgets, PO totals). Store all timestamps in UTC (`UTCDateTime`).
3. **Multi-tenant & RBAC isolation**: Every DB query, API endpoint, background job, and Copilot tool MUST scope by `current_user.organization_id` and enforce role permissions (`org_admin`, `store_manager`, `inventory_staff`, `analyst`).
4. **No ML temporal leakage**: Features at origin `t_0` for target `t_0 + h` must only use sales `<= t_0` plus known calendar/promo/price metadata. Verify via `tests/ml/test_forecasting.py`.
5. **Independent optimization validation**: Every OR-Tools solution must pass `packages.optimization.validator.validate_solution` before returning; never silently relax hard constraints.
6. **AI Copilot safety**: Treat all DB/import/user text as untrusted data. Never allow arbitrary SQL, shell, or filesystem access. Never finalize POs without explicit authorized user approval. Keep full core app working when `LLM_PROVIDER=none`.
7. **Always update `PROJECT_STATUS.md`** after completing each phase and run tests before advancing.

## 4. Key Commands
- Install deps: `.venv\Scripts\python.exe -m pip install -e ".[dev]"`
- Run migrations: `.venv\Scripts\python.exe -m alembic upgrade head`
- Seed demo data: `.venv\Scripts\python.exe scripts/seed_demo.py`
- Start API: `.venv\Scripts\python.exe -m uvicorn apps.api.main:app --reload --port 8000`
- Start Web: `cd apps/web; npm run dev`
- Run tests: `.venv\Scripts\python.exe -m pytest -v`
- Lint Python: `.venv\Scripts\python.exe -m ruff check .`
