# Recruitment remediation execution plan — 2026-12-09

## Scope and evidence

The requested `docs/recruitment-audit/` directory is absent in the supplied checkout. Original audit identifiers, priorities, rubric and gates are unavailable. Do not invent them. Independent findings below use provisional `LOCAL-*` identifiers; reconcile them with original reports when supplied. No audit score is claimed.

The repository has no initial commit and all application files are untracked. Preserve this working tree; do not stage or commit unrelated files or create an empty worktree.

## Tasks

- [x] LOCAL-ML: reproduce future sales price/promotion leakage in training and train/inference skew. Assert feature invariance to future field mutations and parity between training/inference, including store identity. Use only origin-observed price and explicitly supplied known promotion schedules. Verify insufficient-history splits fail before fitting; model promotion uses validation, not test outcomes.
- [x] LOCAL-OPT: reproduce missing supplier minimum spend and incomplete independent validation. Enforce constraints in MILP and validator; reject unknown keys/noninteger quantities; validate every returned feasible plan. Keep exact money checks and honest solver status.
- [x] LOCAL-SIM: reproduce expired stock sales, backorder demand double counting and reconcile batch stock; use captured starts for conservation. Restrict policy access to observed demand. Prevent post-replay forecasts from entering replay decisions and document scenario assumptions.
- [x] LOCAL-AUTH: reproduce same-tenant cross-user conversation reads/writes and actions. Enforce conversation ownership and approval action allowlist. Test direct service and HTTP boundaries.
- [x] LOCAL-DOC: write `docs/REMEDIATION_REPORT.md` mapping all available findings to root cause, changed files, actual tests and remaining limitations. Invalidate unsupported historic benchmark claims; do not rewrite independent audit material. Update `PROJECT_STATUS.md` per verified phase.

For each task: add regression, run it to observe the original failure, implement bounded fix, rerun focused tests and Ruff, retain logs in `docs/remediation-evidence/`. Finally run the complete backend suite, lint and applicable frontend checks, inspect changed files, and document any unavailable validation. Preserve evaluation thresholds and report negative results.

## Completion record

Local implementation tasks verified: 153 backend tests pass; Ruff, pip check, frontend lint/types/build and fresh SQLite migration cycle pass. Original audit reconciliation remains pending because reports are absent. See REMEDIATION_REPORT.md for evidence and limits.
