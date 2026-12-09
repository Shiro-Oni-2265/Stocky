from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api.deps import CurrentUser, get_current_user, require_roles
from packages.domain.audit import record_audit_log
from packages.domain.db import get_db
from packages.domain.models import Supplier
from packages.domain.security import UserRole

router = APIRouter(prefix="/suppliers", tags=["suppliers"])


class SupplierCreate(BaseModel):
    code: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=2, max_length=180)
    contact_email: str | None = None
    phone: str | None = None
    default_lead_time_days: int = Field(default=3, ge=0, le=365)
    reliability_score: Decimal = Field(default=Decimal("0.95"), ge=0, le=1)
    min_order_value: Decimal = Field(default=Decimal("0.00"), ge=0)


class SupplierRead(BaseModel):
    id: str
    code: str
    name: str
    contact_email: str | None
    phone: str | None
    default_lead_time_days: int
    reliability_score: Decimal
    min_order_value: Decimal
    is_active: bool
    is_synthetic: bool


@router.get("", response_model=list[SupplierRead])
def list_suppliers(
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = db.scalars(
        select(Supplier)
        .where(Supplier.organization_id == current_user.organization_id)
        .order_by(Supplier.code)
    ).all()
    return [
        SupplierRead(
            id=r.id,
            code=r.code,
            name=r.name,
            contact_email=r.contact_email,
            phone=r.phone,
            default_lead_time_days=r.default_lead_time_days,
            reliability_score=r.reliability_score,
            min_order_value=r.min_order_value,
            is_active=r.is_active,
            is_synthetic=r.is_synthetic,
        )
        for r in rows
    ]


@router.post("", response_model=SupplierRead, status_code=status.HTTP_201_CREATED)
def create_supplier(
    payload: SupplierCreate,
    current_user: CurrentUser = Depends(
        require_roles(UserRole.ORG_ADMIN.value, UserRole.STORE_MANAGER.value, UserRole.INVENTORY_STAFF.value)
    ),
    db: Session = Depends(get_db),
):
    if db.scalar(
        select(Supplier).where(
            Supplier.organization_id == current_user.organization_id, Supplier.code == payload.code
        )
    ):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Supplier code already exists.")

    sup = Supplier(
        organization_id=current_user.organization_id,
        code=payload.code.strip(),
        name=payload.name.strip(),
        contact_email=payload.contact_email,
        phone=payload.phone,
        default_lead_time_days=payload.default_lead_time_days,
        reliability_score=payload.reliability_score,
        min_order_value=payload.min_order_value,
    )
    db.add(sup)
    db.flush()
    record_audit_log(
        db,
        organization_id=current_user.organization_id,
        user_id=current_user.id,
        action="supplier.create",
        entity_type="supplier",
        entity_id=sup.id,
        details={"code": sup.code},
    )
    db.commit()
    return SupplierRead(
        id=sup.id,
        code=sup.code,
        name=sup.name,
        contact_email=sup.contact_email,
        phone=sup.phone,
        default_lead_time_days=sup.default_lead_time_days,
        reliability_score=sup.reliability_score,
        min_order_value=sup.min_order_value,
        is_active=sup.is_active,
        is_synthetic=sup.is_synthetic,
    )
