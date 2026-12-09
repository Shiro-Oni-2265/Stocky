from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Response,
    UploadFile,
    status,
)
from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api.deps import CurrentUser, get_current_user, require_roles
from packages.data_pipeline.demo_generator import populate_org_with_demo_data
from packages.data_pipeline.importer import ingest_dataset
from packages.data_pipeline.templates import TEMPLATES, generate_template_csv
from packages.domain.db import get_db
from packages.domain.models import ImportJob, Organization
from packages.domain.security import UserRole

router = APIRouter(prefix="/imports", tags=["imports"])

MAX_UPLOAD_BYTES = 15 * 1024 * 1024  # 15 MB safety cap


@router.get("/templates/{dataset_type}")
def download_template(dataset_type: str):
    if dataset_type not in TEMPLATES:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unknown template type.")
    csv_text = generate_template_csv(dataset_type)
    return Response(
        content=csv_text,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{dataset_type}_template.csv"'},
    )


@router.post("/upload")
async def upload_dataset(
    dataset_type: str = Form(...),
    file: UploadFile = File(...),
    current_user: CurrentUser = Depends(
        require_roles(UserRole.ORG_ADMIN.value, UserRole.STORE_MANAGER.value, UserRole.INVENTORY_STAFF.value)
    ),
    db: Session = Depends(get_db),
):
    filename = file.filename or "upload.csv"
    if not (filename.lower().endswith(".csv") or filename.lower().endswith(".xlsx")):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only .csv and .xlsx files are supported.",
        )
    content = await file.read()
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail="File exceeds 15 MB limit.")

    try:
        job = ingest_dataset(
            db=db,
            organization_id=current_user.organization_id,
            dataset_type=dataset_type,
            filename=filename,
            content=content,
            user_id=current_user.id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    return {
        "id": job.id,
        "dataset_type": job.dataset_type,
        "filename": job.filename,
        "file_hash": job.file_hash,
        "status": job.status,
        "total_rows": job.total_rows,
        "inserted_rows": job.inserted_rows,
        "updated_rows": job.updated_rows,
        "skipped_rows": job.skipped_rows,
        "error_count": job.error_count,
        "errors": job.errors_json,
        "created_at": job.created_at.isoformat(),
    }


@router.get("/history")
def list_import_history(
    limit: int = Query(default=30, ge=1, le=100),
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = db.scalars(
        select(ImportJob)
        .where(ImportJob.organization_id == current_user.organization_id)
        .order_by(ImportJob.created_at.desc())
        .limit(limit)
    ).all()
    return [
        {
            "id": r.id,
            "dataset_type": r.dataset_type,
            "filename": r.filename,
            "status": r.status,
            "total_rows": r.total_rows,
            "inserted_rows": r.inserted_rows,
            "updated_rows": r.updated_rows,
            "skipped_rows": r.skipped_rows,
            "error_count": r.error_count,
            "errors": r.errors_json,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


@router.post("/demo-seed")
def load_demo_dataset(
    seed: int = Query(default=42, ge=0, le=999999),
    history_days: int = Query(default=180, ge=30, le=365),
    current_user: CurrentUser = Depends(require_roles(UserRole.ORG_ADMIN.value, UserRole.STORE_MANAGER.value)),
    db: Session = Depends(get_db),
):
    org = db.get(Organization, current_user.organization_id)
    if not org:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Organization not found.")
    result = populate_org_with_demo_data(db, org, seed=seed, history_days=history_days)
    return result
