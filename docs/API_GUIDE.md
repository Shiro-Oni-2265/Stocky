# API Guide (`/api/v1`)

Interactive OpenAPI documentation is available at `/api/v1/docs` and `/api/v1/openapi.json`.

## Authentication & RBAC
- `POST /api/v1/auth/register` — Create new organization + `org_admin` + initial store.
- `POST /api/v1/auth/login` — Authenticate with email/password, returns Bearer JWT.
- `POST /api/v1/auth/demo-login` — Local development shortcut (`403` when `APP_ENV=production`).
- `GET /api/v1/auth/me` — Current authenticated user profile.

All protected endpoints enforce `organization_id` isolation and role permissions (`org_admin`, `store_manager`, `inventory_staff`, `analyst`).

## Endpoint Catalog
- **Organizations & Jobs:** `GET/PATCH /organizations/current`, `GET/POST /organizations/users`, `GET /jobs`, `GET /jobs/{job_id}`
- **Retail Master Data:** `GET/POST /stores`, `GET/POST /suppliers`, `GET/POST/PATCH/DELETE /products`, `GET /products/{id}`, `GET /products/categories`
- **Inventory & Sales:** `GET /inventory`, `GET/POST /inventory/movements`, `GET /sales`, `GET /inventory/intelligence`
- **Data Ingestion:** `GET /imports/templates/{type}`, `POST /imports/upload`, `GET /imports/history`, `POST /imports/demo-seed`
- **Dashboard:** `GET /dashboard/executive`
- **Forecasting & MLOps:** `POST /models/train`, `GET /models`, `GET /experiments`, `POST /models/{id}/promote`, `GET /models/drift`, `POST /forecasts/generate`, `GET /forecasts`
- **Anomalies:** `GET /anomalies`, `POST /anomalies/detect`, `PATCH /anomalies/{id}`, `GET /anomalies/benchmark`
- **Optimization, Simulation & Scenarios:** `POST /optimization/run`, `GET /recommendations`, `POST /simulations/run`, `GET /simulations`, `GET/POST /scenarios`
- **Purchasing Workflow:** `GET/POST /purchase-orders`, `POST /purchase-orders/from-optimization`, `PATCH /purchase-orders/{id}`, `POST /purchase-orders/{id}/status`, `POST /purchase-orders/{id}/receive`
- **Copilot:** `GET /copilot/conversations`, `GET /copilot/conversations/{id}/messages`, `POST /copilot/chat`, `POST /copilot/chat/stream` (SSE), `POST /copilot/approvals/{execution_id}/approve|reject`
- **Reports, Notifications & ERP:** `GET /reports/{report_type}?format=json|csv`, `GET /notifications`, `POST /notifications/evaluate`, `POST /notifications/{id}/read`, `GET /erp/connection`, `POST /erp/connection/test`, `POST /erp/sync`
- **Health & Metrics:** `GET /api/v1/health`, `GET /api/v1/health/ready`, `GET /metrics`
