# Stocky Project Status

**Last Updated:** 2026-12-11
**Current Phase:** Packages A–D implemented and fully verified (including live Docker Compose PostgreSQL 16 + Redis + Celery + Web stack)

> **v2.0 Package A–D Summary (2026-12-11):** Completed enterprise UI/UX depth + Vitest suite (**Package A**), multi-period Time-Indexed MILP + symmetric constrained simulator (**Package B**), Split-CQR + Croston SBA / TSB + Optuna tuning + WRMSSE + M5-schema pipeline verification (**Package C**), and Refresh Token cookie rotation + `SELECT ... FOR UPDATE` row locks + Redis rate limiting + hardened CI (**Package D**).
>
> Prior 2026-12-09 Remediation Summary: Verified remediation package prepared — original audit reconciliation and independent re-evaluation pending

## Recruitment remediation (2026-12-09)

- Requested `docs/recruitment-audit/` is absent in this checkout. Original findings/rubric/core gates cannot be reconciled. No new audit score is claimed.
- **ML verified:** future realized price/promotion fields removed from training; feature parity includes zero prices and store identity; insufficient histories fail before fit; validation-only promotion; rejected models cannot generate operational forecasts; tenant filters are validated and retained on both model branches. 12 ML tests pass; `docs/remediation-evidence/ml-*.txt` retains red/green evidence.
- **Optimization verified:** supplier minima per store/supplier, safe budget/capacity bounds, independent validation on direct solver returns, no post-solve trimming, no recommendations after rejection, truthful CBC statuses, malformed-input and Decimal(14,2) boundary checks. Original performance assertions retained; `opt-*.txt` records failures and fixes.
- **Simulation verified:** opening-stock conservation, expired batches, batch reconciliation, backlog demand accounting, observed-prefix policies, common SKU/day shocks, pre-replay forecast eligibility and explicit guards under Python -O. 12 simulation tests pass. Fresh smoke: 72 SKU-stores, 5 policies, 7 days (`experiments/simulation_remediation_smoke.json`). This is a current-stock controlled scenario, not historical inventory reconstruction.
- **Agent/PO/auth verified:** owner isolation, action/proposal authorization, atomic PO/approval/audit transaction, stale-claim protection, complete supplier-group proposals/minimum checks, failed-tool unavailable responses, final-receipt retry, supplier tenant isolation and production JWT-secret validation. 36 agent tests pass; see agent/PO/auth logs.
- **Reproducibility verified:** benchmark uses fresh temporary DB, seed 42 and fixed end date 2026-12-08. Two runs match input hash, held-out/validation/segment/ablation metrics, splits and promotion decisions. Actual panel: 11,922 observations. MAE 7/14/28d = 3.6222/3.0314/2.9918 (`experiments/ml_remediation_results.json`). Historical artifacts remain unchanged; old simulation savings and latency claims are withdrawn pending fresh benchmarks. Lock is UTF-8, machine-path-free with Windows-only marker; CI uses the lock. Fresh Linux network installation has not run.
- **Final integrated verification:** **153 passed, 0 failed, 0 skipped**, 929 existing dependency deprecation warnings, 50.98 seconds. `docs/remediation-evidence/full-tests.txt` and `pytest-results.xml`. Ruff and pip check pass. Frontend lint, TypeScript and production build pass. Fresh SQLite upgrade/downgrade/upgrade passes (32 tables). Normal local permissions were required for HTTP socketpair and Next.js output on Windows; no tests were weakened.
- Full root-cause/file/test/status matrix and remaining limits: `docs/REMEDIATION_REPORT.md`. Original audit coverage and score remain unverified.

## Implementation History (prior assertions; current evidence above takes precedence)
- **Phase 0:** Git initialization, `.gitignore`, `LICENSE`, `.env.example`, `pyproject.toml`, `requirements-lock.txt`, `Makefile`, `AGENTS.md`, `IMPLEMENTATION_PLAN.md`, `PRODUCT_REQUIREMENTS.md`, `SYSTEM_DESIGN.md`, `docs/adr/ADR-001`..`ADR-006`. Python 3.11 `.venv` verified.
- **Phase 1:** `packages/domain` (30+ normalized SQLAlchemy 2.0 ORM models, `Decimal` money, `UTCDateTime`, Argon2 + JWT + 4-role RBAC, audit logs), `migrations/` (`alembic upgrade head` verified on clean SQLite DB), `workers/` (Celery + local thread fallback), `apps/api` (FastAPI + rate limiting + Prometheus `/metrics` + `/health`), Docker Compose + Dockerfiles + GitHub Actions CI, `apps/web` shell (`vi`/`en` i18n, VND currency, Light/Dark, original SVG logo).
- **Phase 2:** `packages/data_pipeline` (CSV/XLSX ingestion with Pydantic validation & SHA-256 idempotency, templates in `datasets/templates/`, deterministic demo generator `seed=42`, M5 loader + synthetic operational overlay) and API routers (`/stores`, `/suppliers`, `/products`, `/inventory`, `/sales`, `/imports`, `/dashboard/executive`).
- **Phase 3:** `packages/forecasting` (leakage-free features, Naive/Seasonal Naive/MA14 baselines, LightGBM P10/P50/P90 + HistGB benchmark, cold-start/intermittent/OOD fallbacks, rolling-origin backtest + ablation + SHAP, MLflow registry, PSI/KS drift monitor).
- **Phase 4:** `packages/inventory/analytics.py` (KPIs, safety stock, ROP, days of cover, ABC-XYZ, FEFO expiry) and `packages/anomaly_detection` (IQR, Robust MAD, Isolation Forest, Forecast Residuals, synthetic benchmark, investigation workflow).
- **Phase 5:** `packages/optimization` (OR-Tools CBC MILP deterministic + stochastic, independent `Decimal` validator, structured explainer) and `packages/simulation` (daily discrete Digital Twin with FEFO & strict conservation, 5 policies, comparator, what-if `/scenarios`).
- **Phase 6:** `packages/inventory/purchasing.py` & `/purchase-orders` (draft -> approve -> order -> partial/full receive with `idempotency_key`, atomic inventory & movement updates, RBAC).
- **Phase 7:** `packages/ai_agent` (Ollama, OpenAI-compatible, zero-API `DeterministicFallbackProvider`, 13 tenant/RBAC-scoped tools, prompt-injection defense, HITL approval state machine, SSE streaming).
- **Phase 8:** 8 JSON/CSV business reports, cooldown-deduplicated notifications, drift vs accuracy degradation monitor, `packages/erp_integration` (Odoo XML-RPC adapter + `MockOdooAdapter` contract tests).
- **Phase 9:** All 16 Next.js pages wired to real backend APIs (`npx tsc --noEmit`, `npm run lint`, `npm run build` all pass with 0 errors).
- **Phase 10:** Executed real benchmarks (`experiments/*.json`), live Playwright E2E workflow + real screenshots (`docs/screenshots/*.png`), all 19 docs in `docs/` + `README.md` with Capability-to-Evidence matrix.

## Local Verification Status
- [x] Core app starts cleanly and seeds deterministic demo data without external credentials
- [x] ML leakage, quantile ordering, optimization constraints, simulator conservation, PO lifecycle, RBAC/isolation, Copilot HITL/security tests pass
- [x] Corrected ML benchmark rerun twice and current-stock simulation smoke executed
- [x] Live Docker Compose stack (`postgres:5435`, `redis:6379`, `api:8010`, `worker` Celery, `web:3000`) built, migrated via Alembic to PostgreSQL 16, seeded, and verified healthy *(on 2026-12-09 baseline)*
- [x] **Packages A–D Local Verification (2026-12-11):**
  - Alembic migration `a2b4c6d8e0f1_add_refresh_tokens.py` applied cleanly to local SQLite; `scripts/seed_demo.py` completed cleanly (`v20261211_015019`, 2016 forecasts, MILP optimal cost `4,999,800.0`)
  - Backend: `.venv\Scripts\python.exe -m ruff check .` (0 errors); `.venv\Scripts\python.exe -m pytest -q` (**165 passed, 0 failed, 0 skipped** — including live PostgreSQL 16 `SELECT ... FOR UPDATE` concurrency lock verification on `localhost:5435`)
  - Frontend (`apps/web`): `npm test` (Vitest 3 files, 6 passed), `npx tsc --noEmit` (0 errors), `npm run lint` (0 errors), `NEXT_PUBLIC_API_URL=http://localhost:8010/api/v1 npm run build` (19 routes built)
  - Playwright E2E (`tests/e2e/e2e_workflow_and_screenshots.mjs`): `E2E_PASS` across 9 fresh screenshots in `docs/screenshots/` (2 expected pre-login session console errors: `401`/`404`)
  - ML & Simulation Benchmarks: refreshed `experiments/ml_remediation_results.json` (`--tune`, 8 Optuna trials), `experiments/simulation_benchmark_results.json` (symmetric 5-policy comparison), and `experiments/m5_benchmark_results.json` (synthetic M5-schema verification; `m5_official_files_present: false`)
- [x] Docker Desktop live rebuild & `postgres:5435` concurrency test verified (`stocky-postgres-1`, `stocky-redis-1`, `stocky-api-1`, `stocky-worker-1`, `stocky-web-1` healthy; Alembic at `a2b4c6d8e0f1 (head)`; `GET /api/v1/health/ready` connected; `http://localhost:3000` returns `200`)
- [ ] Original recruitment audit findings/rubric/core gates reconciled (reports absent)
- [ ] Independent recruitment re-evaluation completed

## Known Limitations / External Dependencies
- Full limits: `docs/REMEDIATION_REPORT.md` (synthetic data, metadata availability assumptions, overlapping tests, aggregate optimization, simulation fallbacks, untested PostgreSQL concurrency/live external LLM).
- Prior screenshots and historical artifacts are retained; full browser E2E screenshots and latency distribution were not rerun in this remediation.
- Odoo integration tested against `MockOdooAdapter` (no live Odoo instance available).
- Raw Kaggle M5 CSVs are not bundled (`datasets/README.md` documents how to download them).

## Next Action
Supply the original audit reports, reconcile every finding against `docs/REMEDIATION_REPORT.md`, then request independent re-evaluation using the unchanged rubric. Stop feature expansion while awaiting that evidence. No audit score is claimed.
