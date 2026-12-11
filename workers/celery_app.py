from typing import Any

from celery import Celery

from packages.domain.config import get_settings

settings = get_settings()

celery_app = Celery(
    "stocky_workers",
    broker=settings.redis_url,
    backend=settings.redis_url,
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    task_soft_time_limit=600,
)


@celery_app.task(name="stocky.execute_job")
def execute_job_task(job_id: str, job_type: str, payload: dict[str, Any]) -> dict[str, Any]:
    from packages.domain.db import SessionLocal, utc_now
    from packages.domain.models import BackgroundJob

    with SessionLocal() as db:
        job = db.get(BackgroundJob, job_id)
        if not job:
            return {"status": "missing"}
        job.status = "running"
        job.started_at = utc_now()
        job.progress_pct = 15
        db.commit()

        try:
            result: dict[str, Any] = {}
            if job_type == "train_forecast_model":
                from apps.api.routers.forecasting import train_and_generate_for_org

                result = train_and_generate_for_org(
                    db,
                    job.organization_id,
                    horizon_days=int(payload.get("horizon_days", 28)),
                    random_seed=int(payload.get("random_seed", 42)),
                )
            job.status = "completed"
            job.progress_pct = 100
            job.result_json = result
            job.finished_at = utc_now()
            db.commit()
            return result
        except Exception as exc:
            db.rollback()
            job = db.get(BackgroundJob, job_id)
            if job:
                job.status = "failed"
                job.error_message = str(exc)[:1000]
                job.finished_at = utc_now()
                db.commit()
            raise
