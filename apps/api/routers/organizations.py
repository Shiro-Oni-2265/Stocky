from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api.deps import CurrentUser, get_current_user, require_roles
from packages.domain.audit import record_audit_log
from packages.domain.db import get_db
from packages.domain.models import Organization, User
from packages.domain.security import UserRole, hash_password

router = APIRouter(prefix="/organizations", tags=["organizations"])


class OrganizationRead(BaseModel):
    id: str
    name: str
    slug: str
    business_type: str
    default_currency: str
    default_locale: str
    timezone: str
    holding_cost_rate_annual: Decimal
    default_service_level: Decimal
    warehouse_capacity_units: int
    settings_json: dict


class OrganizationUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=180)
    business_type: str | None = Field(default=None, max_length=64)
    default_currency: str | None = Field(default=None, max_length=8)
    default_locale: Literal["vi", "en"] | None = None
    timezone: str | None = Field(default=None, max_length=64)
    holding_cost_rate_annual: Decimal | None = Field(default=None, ge=0, le=1)
    default_service_level: Decimal | None = Field(default=None, ge=Decimal("0.50"), le=Decimal("0.999"))
    warehouse_capacity_units: int | None = Field(default=None, ge=1)
    settings_json: dict | None = None


class OrgUserCreate(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=150)
    password: str = Field(min_length=8, max_length=128)
    role: Literal["org_admin", "store_manager", "inventory_staff", "analyst"] = "inventory_staff"
    preferred_locale: Literal["vi", "en"] = "vi"


class OrgUserRead(BaseModel):
    id: str
    email: str
    full_name: str
    role: str
    is_active: bool
    preferred_locale: str


@router.get("/current", response_model=OrganizationRead)
def get_current_organization(
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    org = db.get(Organization, current_user.organization_id)
    if not org:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Organization not found.")
    return OrganizationRead(
        id=org.id,
        name=org.name,
        slug=org.slug,
        business_type=org.business_type,
        default_currency=org.default_currency,
        default_locale=org.default_locale,
        timezone=org.timezone,
        holding_cost_rate_annual=org.holding_cost_rate_annual,
        default_service_level=org.default_service_level,
        warehouse_capacity_units=org.warehouse_capacity_units,
        settings_json=org.settings_json,
    )


@router.patch("/current", response_model=OrganizationRead)
def update_current_organization(
    payload: OrganizationUpdate,
    current_user: CurrentUser = Depends(require_roles(UserRole.ORG_ADMIN.value, UserRole.STORE_MANAGER.value)),
    db: Session = Depends(get_db),
):
    org = db.get(Organization, current_user.organization_id)
    if not org:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Organization not found.")

    updates = payload.model_dump(exclude_unset=True)
    for key, val in updates.items():
        if key == "settings_json" and isinstance(val, dict):
            merged = dict(org.settings_json or {})
            merged.update(val)
            org.settings_json = merged
        else:
            setattr(org, key, val)

    record_audit_log(
        db,
        organization_id=org.id,
        user_id=current_user.id,
        action="organization.update",
        entity_type="organization",
        entity_id=org.id,
        details={"fields": list(updates.keys())},
    )
    db.commit()
    db.refresh(org)
    return OrganizationRead(
        id=org.id,
        name=org.name,
        slug=org.slug,
        business_type=org.business_type,
        default_currency=org.default_currency,
        default_locale=org.default_locale,
        timezone=org.timezone,
        holding_cost_rate_annual=org.holding_cost_rate_annual,
        default_service_level=org.default_service_level,
        warehouse_capacity_units=org.warehouse_capacity_units,
        settings_json=org.settings_json,
    )


@router.get("/users", response_model=list[OrgUserRead])
def list_org_users(
    current_user: CurrentUser = Depends(require_roles(UserRole.ORG_ADMIN.value, UserRole.STORE_MANAGER.value)),
    db: Session = Depends(get_db),
):
    users = db.scalars(
        select(User).where(User.organization_id == current_user.organization_id).order_by(User.created_at.asc())
    ).all()
    return [
        OrgUserRead(
            id=u.id,
            email=u.email,
            full_name=u.full_name,
            role=u.role,
            is_active=u.is_active,
            preferred_locale=u.preferred_locale,
        )
        for u in users
    ]


@router.post("/users", response_model=OrgUserRead, status_code=status.HTTP_201_CREATED)
def create_org_user(
    payload: OrgUserCreate,
    current_user: CurrentUser = Depends(require_roles(UserRole.ORG_ADMIN.value)),
    db: Session = Depends(get_db),
):
    if db.scalar(select(User).where(User.email == payload.email.lower())):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already exists.")
    user = User(
        organization_id=current_user.organization_id,
        email=payload.email.lower(),
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
        role=payload.role,
        preferred_locale=payload.preferred_locale,
    )
    db.add(user)
    db.flush()
    record_audit_log(
        db,
        organization_id=current_user.organization_id,
        user_id=current_user.id,
        action="user.create",
        entity_type="user",
        entity_id=user.id,
        details={"email": user.email, "role": user.role},
    )
    db.commit()
    return OrgUserRead(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        is_active=user.is_active,
        preferred_locale=user.preferred_locale,
    )
