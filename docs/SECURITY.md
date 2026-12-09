# Security Architecture & Controls

## 1. Authentication & Authorization
- Passwords hashed with **Argon2id** (`argon2-cffi`).
- Stateless Bearer **JWT** access tokens (`PyJWT`) carrying `sub`, `org_id`, and `role`.
- Four RBAC roles enforced server-side (`org_admin`, `store_manager`, `inventory_staff`, `analyst`).
- `POST /api/v1/auth/demo-login` is explicitly blocked (`HTTP 403`) when `APP_ENV=production`.

## 2. Multi-Tenant Data Isolation
Every query, mutation, background job, report, and AI Copilot tool scopes explicitly by `current_user.organization_id`. Cross-organization resource IDs return `404` or `403`.

## 3. Input, File & API Hardening
- Strict Pydantic v2 request schemas and CSV/XLSX row validation.
- File upload extension allowlist (`.csv`, `.xlsx`) and 15 MB size limit.
- Sliding-window API rate limiting (`RateLimitMiddleware`).
- Global exception handler prevents internal stack trace leakage to clients.
- All sensitive operations (`auth.*`, `product.*`, `po.*`, `anomaly.*`, `copilot.action_*`, `erp.sync`) logged to `audit_logs`.
- Note on Dependency Security: Pin versions in `pyproject.toml` and `requirements-lock.txt`; run `pip-audit` / `npm audit` in security reviews before production deployment.
