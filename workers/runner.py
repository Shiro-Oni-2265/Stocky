import threading
from collections.abc import Callable
from typing import Any

from sqlalchemy.orm import Session

from packages.domain.config import get_settings
from packages.domain.db import SessionLocal, utc_now
from packages.domain.models import BackgroundJob


def create_background_job(
    db: Session,
    organization_id: str,
    job_type: str,
    payload: dict[str, Any] | None = None,
    user_id: str | None = None,
) -> BackgroundJob:
    job = BackgroundJob(
        organization_id=organization_id,
        job_type=job_type,
        status="queued",
        progress_pct=0,
        payload_json=payload or {},
        created_by=user_id,
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    return job


def _run_job_sync(job_id: str, fn: Callable[[Session, BackgroundJob], dict[str, Any]]) -> None:
    db = SessionLocal()
    try:
        job = db.get(BackgroundJob, job_id)
        if not job:
            return
        job.status = "running"
        job.started_at = utc_now()
        job.progress_pct = 10
        db.commit()

        result = fn(db, job)
        job = db.get(BackgroundJob, job_id)
        if job:
            job.status = "completed"
            job.progress_pct = 100
            job.result_json = result
            job.finished_at = utc_now()
            db.commit()
    except Exception as exc:
        db.rollback()
        job = db.get(BackgroundJob, job_id)
        if job:
            job.status = "failed"
            job.error_message = str(exc)[:1000]
            job.finished_at = utc_now()
            db.commit()
    finally:
        db.close()


def submit_job(
    db: Session,
    organization_id: str,
    job_type: str,
    fn: Callable[[Session, BackgroundJob], dict[str, Any]],
    payload: dict[str, Any] | None = None,
    user_id: str | None = None,
    run_inline: bool = False,
) -> BackgroundJob:
    job = create_background_job(db, organization_id, job_type, payload, user_id)
    settings = get_settings()
    if run_inline:
        _run_job_sync(job.id, fn)
        db.refresh(job)
        return job

    if settings.job_backend == "celery":
        # Dispatch registered celery task or fall back to local thread if broker unavailable
        try:
            from workers.celery_app import celery_app

            celery_app.send_task("stocky.execute_job", args=[job.id, job_type, payload or {}])
            return job
        except Exception:
            pass

    thread = threading.Thread(target=_run_job_sync, args=(job.id, fn), daemon=True)
    thread.start()
    return job
