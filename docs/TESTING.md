# Testing & Quality Assurance Guide

## 1. Test Pyramid
- **Unit (`tests/unit/`):** Password hashing, JWT tokens, RBAC, inventory formulas (zero demand, safety stock, FEFO batches, missing batch flag), all 4 anomaly detectors + synthetic benchmark.
- **Machine Learning (`tests/ml/`):** Temporal leakage mutation check, quantile ordering ($0 \le P10 \le P50 \le P90$), non-negativity, cold-start & intermittent fallbacks, joblib serialization reproducibility, baseline execution.
- **Optimization (`tests/optimization/`):** Zero budget, insufficient budget, impossible capacity (clean infeasibility), MOQ, pack size divisibility, zero demand, excess inventory, deterministic & stochastic modes, 100-SKU solve latency (<5s), independent `Decimal` validator.
- **Simulation (`tests/simulation/`):** Daily inventory conservation invariant, no duplicate deliveries, exact lead-time arrivals, lost sales, FEFO expiration, reproducible seeds, 5-policy comparator.
- **AI Agent (`tests/agent/`):** Tool selection, grounded numerical responses, prompt injection resistance, unauthorized approval rejection, HITL draft PO staging, invalid parameter rejection, provider failure fallback.
- **Integration (`tests/integration/`):** Auth/health/metrics, CSV & XLSX validation/idempotency, multi-tenant isolation, full PO lifecycle (`draft -> approved -> ordered -> partial receive -> full receive -> idempotent replay`), 8 JSON/CSV reports, cooldown notifications, Odoo mock contract, drift vs degradation separation.
- **End-to-End (`tests/e2e/`):** Full browser workflow against live FastAPI + Next.js servers.

## 2. Running Tests
```powershell
.venv\Scripts\python.exe -m pytest -v
.venv\Scripts\python.exe -m ruff check .
cd apps/web; npm test; npx tsc --noEmit; npm run lint; npm run build
```

### Packages A–D Verification Record (2026-12-11)
- **Python Backend & Engines (`.venv\Scripts\python.exe -m pytest -q`):** **165 passed, 0 failed, 0 skipped** (including live PostgreSQL 16 row-lock concurrency test `tests/integration/test_production_hardening.py::test_postgres_row_locks_prevent_race_conditions_under_concurrency` against `localhost:5435`).
- **Ruff Lint (`.venv\Scripts\python.exe -m ruff check .`):** 0 errors.
- **Frontend (`apps/web`):** Vitest `npm test` (3 files, 6 passed), `npx tsc --noEmit` (0 errors), `npm run lint` (0 errors), production `npm run build` (19 routes).
- **Playwright E2E (`tests/e2e/e2e_workflow_and_screenshots.mjs`):** `E2E_PASS` against local FastAPI (`:8010`) + Next.js (`:3000`) with 9 refreshed screenshots in `docs/screenshots/`. Note: 2 console errors observed on login/page init (`401 Unauthorized` on unauthenticated `/auth/refresh` probe and `404 Not Found`).

## 3. Recruitment remediation regressions

`docs/REMEDIATION_REPORT.md` maps independently reproduced failures to fixes and retained red/green logs. The source recruitment reports were absent from the supplied checkout; local test success does not certify the unavailable independent rubric/gates or a score.

New coverage includes training/inference feature parity under future-field mutation, validation-only promotion, rejected-model generation prevention, forecast filter/tenant validation on both model branches, supplier minimum aggregation and safe MILP bounds, exact independent validation, truthful CBC statuses, finite/precision input boundaries, simulator corruption/expiry/backorders/forecast eligibility, runtime guards under `python -O`, conversation ownership, action dispatch/proposal validation, stale approval claims and transaction rollback, complete supplier proposals, final-receipt idempotency, and production JWT configuration.

Run the full suite without skipping HTTP tests. On this Windows host, the restricted sandbox blocks the local asyncio socketpair and hangs TestClient startup; the verified run used normal local permissions. This is recorded in diagnostic logs, not bypassed by weakening fixtures.

Reproduce the fixed-calendar ML experiment with `.venv\Scripts\python.exe scripts/run_ml_benchmark.py`. The default output is `experiments/ml_remediation_results.json`; `--output` writes a second independent run. Compare input fingerprint, metrics and splits, not runtime timestamps. Earlier benchmark files are historical artifacts. Dependency deprecation warnings remain visible.
