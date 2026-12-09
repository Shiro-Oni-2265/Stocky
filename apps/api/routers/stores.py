from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api.deps import CurrentUser, get_current_user, require_roles
from packages.domain.audit import record_audit_log
from packages.domain.db import get_db
from packages.domain.models import Store
from packages.domain.security import UserRole

router = APIRouter(prefix="/stores", tags=["stores"])


class StoreCreate(BaseModel):
    code: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=2, max_length=180)
    address: str | None = Field(default=None, max_length=300)
    capacity_units: int = Field(default=5000, ge=1)


class StoreRead(BaseModel):
    id: str
    code: str
    name: str
    address: str | None
    capacity_units: int
    is_active: bool
    is_synthetic: bool


@router.get("", response_model=list[StoreRead])
def list_stores(
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = db.scalars(
        select(Store).where(Store.organization_id == current_user.organization_id).order_by(Store.code)
    ).all()
    return [
        StoreRead(
            id=r.id,
            code=r.code,
            name=r.name,
            address=r.address,
            capacity_units=r.capacity_units,
            is_active=r.is_active,
            is_synthetic=r.is_synthetic,
        )
        for r in rows
    ]


@router.post("", response_model=StoreRead, status_code=status.HTTP_201_CREATED)
def create_store(
    payload: StoreCreate,
    current_user: CurrentUser = Depends(require_roles(UserRole.ORG_ADMIN.value, UserRole.STORE_MANAGER.value)),
    db: Session = Depends(get_db),
):
    if db.scalar(
        select(Store).where(Store.organization_id == current_user.organization_id, Store.code == payload.code)
    ):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Store code already exists.")
    store = Store(
        organization_id=current_user.organization_id,
        code=payload.code.strip(),
        name=payload.name.strip(),
        address=payload.address,
        capacity_units=payload.capacity_units,
    )
    db.add(store)
    db.flush()
    record_audit_log(
        db,
        organization_id=current_user.organization_id,
        user_id=current_user.id,
        action="store.create",
        entity_type="store",
        entity_id=store.id,
        details={"code": store.code},
    )
    db.commit()
    return StoreRead(
        id=store.id,
        code=store.code,
        name=store.name,
        address=store.address,
        capacity_units=store.capacity_units,
        is_active=store.is_active,
        is_synthetic=store.is_synthetic,
    )
