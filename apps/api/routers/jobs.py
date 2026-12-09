from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api.deps import CurrentUser, get_current_user
from apps.api.schemas.common import JobRead
from packages.domain.db import get_db
from packages.domain.models import BackgroundJob

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.get("", response_model=list[JobRead])
def list_jobs(
    limit: int = Query(default=25, ge=1, le=100),
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = db.scalars(
        select(BackgroundJob)
        .where(BackgroundJob.organization_id == current_user.organization_id)
        .order_by(BackgroundJob.created_at.desc())
        .limit(limit)
    ).all()
    return [
        JobRead(
            id=r.id,
            job_type=r.job_type,
            status=r.status,
            progress_pct=r.progress_pct,
            payload_json=r.payload_json,
            result_json=r.result_json,
            error_message=r.error_message,
            created_at=r.created_at,
            started_at=r.started_at,
            finished_at=r.finished_at,
        )
        for r in rows
    ]


@router.get("/{job_id}", response_model=JobRead)
def get_job(
    job_id: str,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    job = db.get(BackgroundJob, job_id)
    if not job or job.organization_id != current_user.organization_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found.")
    return JobRead(
        id=job.id,
        job_type=job.job_type,
        status=job.status,
        progress_pct=job.progress_pct,
        payload_json=job.payload_json,
        result_json=job.result_json,
        error_message=job.error_message,
        created_at=job.created_at,
        started_at=job.started_at,
        finished_at=job.finished_at,
    )
