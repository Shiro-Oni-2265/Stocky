# Deployment & Operations Guide

## 1. Deployment Architecture

```mermaid
flowchart LR
    Client["Browser / Client"] --> Web["Next.js Web (:3000)"]
    Web --> API["FastAPI API (:8000)"]
    API --> PG[("PostgreSQL 16")]
    API --> Redis[("Redis 7")]
    Redis --> Worker["Celery Worker"]
    Worker --> PG
    API -.-> MLflow["MLflow Server (:5000, profile: mlflow)"]
```

## 2. Docker Compose Startup (Linux/macOS & Windows PowerShell)
```powershell
Copy-Item .env.example .env
docker compose up --build -d
# Optional MLflow UI profile:
docker compose --profile mlflow up -d
```

## 3. Local Development Startup (Zero Docker Required)
```powershell
.venv\Scripts\python.exe -m alembic upgrade head
.venv\Scripts\python.exe scripts/seed_demo.py
.venv\Scripts\python.exe -m uvicorn apps.api.main:app --host 0.0.0.0 --port 8000
# In a second terminal:
cd apps/web; npm run dev
```

## 4. Operational Recovery & Backups
- **PostgreSQL backup:** `pg_dump -U stocky -Fc stocky > stocky_backup.dump`
- **Restore:** `pg_restore -U stocky -d stocky --clean stocky_backup.dump`
- **Model Rollback:** Call `POST /api/v1/models/{previous_validated_id}/promote` or use `/models` UI.
- **Health Checks:** `GET /api/v1/health` (liveness) and `GET /api/v1/health/ready` (DB readiness).
