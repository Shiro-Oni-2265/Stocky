import re
import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from apps.api.deps import CurrentUser, get_current_user
from packages.domain.audit import record_audit_log
from packages.domain.config import get_settings
from packages.domain.db import get_db, utc_now
from packages.domain.models import Organization, RefreshToken, Store, User
from packages.domain.security import (
    UserRole,
    create_access_token,
    generate_refresh_token_pair,
    hash_password,
    hash_refresh_token,
    verify_password,
)

router = APIRouter(prefix="/auth", tags=["auth"])


class RegisterRequest(BaseModel):
    organization_name: str = Field(min_length=2, max_length=180)
    business_type: str = Field(default="convenience_store", max_length=64)
    full_name: str = Field(min_length=2, max_length=150)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    preferred_locale: Literal["vi", "en"] = "vi"
    store_name: str = Field(default="Main Store", min_length=2, max_length=180)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class DemoLoginRequest(BaseModel):
    role: Literal["org_admin", "store_manager", "inventory_staff", "analyst"] = "org_admin"


class UserProfile(BaseModel):
    id: str
    organization_id: str
    email: str
    full_name: str
    role: str
    preferred_locale: str
    last_login_at: datetime | None = None


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserProfile


def _slugify(name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "org"
    return base[:60]


def _set_refresh_cookie(response: Response, raw_token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        key=settings.refresh_cookie_name,
        value=raw_token,
        httponly=True,
        samesite="lax",
        secure=(settings.app_env == "production"),
        path="/api/v1/auth",
        max_age=settings.refresh_token_expire_days * 86400,
    )


def _clear_refresh_cookie(response: Response) -> None:
    settings = get_settings()
    response.delete_cookie(
        key=settings.refresh_cookie_name,
        httponly=True,
        samesite="lax",
        path="/api/v1/auth",
    )


def _issue_session_tokens(
    db: Session,
    user: User,
    response: Response,
    request: Request | None = None,
    family_id: str | None = None,
) -> tuple[str, RefreshToken]:
    settings = get_settings()
    raw_refresh, refresh_hash = generate_refresh_token_pair()
    fam = family_id or str(uuid.uuid4())
    rt = RefreshToken(
        user_id=user.id,
        organization_id=user.organization_id,
        token_hash=refresh_hash,
        family_id=fam,
        expires_at=utc_now() + timedelta(days=settings.refresh_token_expire_days),
        ip_address=request.client.host if request and request.client else None,
    )
    db.add(rt)
    db.flush()
    _set_refresh_cookie(response, raw_refresh)
    access = create_access_token(user.id, user.organization_id, user.role)
    return access, rt


def _as_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt


@router.post("/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def register(
    payload: RegisterRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    existing = db.scalar(select(User).where(User.email == payload.email.lower()))
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email is already registered.")

    base_slug = _slugify(payload.organization_name)
    slug = base_slug
    idx = 1
    while db.scalar(select(Organization).where(Organization.slug == slug)):
        idx += 1
        slug = f"{base_slug}-{idx}"

    org = Organization(
        name=payload.organization_name.strip(),
        slug=slug,
        business_type=payload.business_type,
        default_locale=payload.preferred_locale,
    )
    db.add(org)
    db.flush()

    store = Store(
        organization_id=org.id,
        code="STORE-01",
        name=payload.store_name.strip(),
    )
    db.add(store)

    user = User(
        organization_id=org.id,
        email=payload.email.lower(),
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
        role=UserRole.ORG_ADMIN.value,
        preferred_locale=payload.preferred_locale,
        last_login_at=utc_now(),
    )
    db.add(user)
    db.flush()

    token, _ = _issue_session_tokens(db, user, response, request=request)
    record_audit_log(
        db,
        organization_id=org.id,
        user_id=user.id,
        action="auth.register",
        entity_type="organization",
        entity_id=org.id,
        details={"email": user.email},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()

    return AuthResponse(
        access_token=token,
        user=UserProfile(
            id=user.id,
            organization_id=user.organization_id,
            email=user.email,
            full_name=user.full_name,
            role=user.role,
            preferred_locale=user.preferred_locale,
            last_login_at=user.last_login_at,
        ),
    )


@router.post("/login", response_model=AuthResponse)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    user = db.scalar(select(User).where(User.email == payload.email.lower()))
    if not user or not user.is_active or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )
    user.last_login_at = utc_now()
    token, _ = _issue_session_tokens(db, user, response, request=request)
    record_audit_log(
        db,
        organization_id=user.organization_id,
        user_id=user.id,
        action="auth.login",
        entity_type="user",
        entity_id=user.id,
        ip_address=request.client.host if request.client else None,
    )
    db.commit()

    return AuthResponse(
        access_token=token,
        user=UserProfile(
            id=user.id,
            organization_id=user.organization_id,
            email=user.email,
            full_name=user.full_name,
            role=user.role,
            preferred_locale=user.preferred_locale,
            last_login_at=user.last_login_at,
        ),
    )


@router.post("/demo-login", response_model=AuthResponse)
def demo_login(
    payload: DemoLoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    settings = get_settings()
    if not settings.is_demo_auth_allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Demo authentication is disabled in production.",
        )

    role_emails = {
        "org_admin": "admin@stocky.demo",
        "store_manager": "manager@stocky.demo",
        "inventory_staff": "staff@stocky.demo",
        "analyst": "analyst@stocky.demo",
    }
    target_email = role_emails[payload.role]
    user = db.scalar(select(User).where(User.email == target_email))
    if not user:
        from packages.data_pipeline.demo_generator import ensure_demo_organization_seeded

        ensure_demo_organization_seeded(db)
        user = db.scalar(select(User).where(User.email == target_email))

    if not user or not user.is_active:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Demo user not available.")

    user.last_login_at = utc_now()
    token, _ = _issue_session_tokens(db, user, response, request=request)
    db.commit()
    return AuthResponse(
        access_token=token,
        user=UserProfile(
            id=user.id,
            organization_id=user.organization_id,
            email=user.email,
            full_name=user.full_name,
            role=user.role,
            preferred_locale=user.preferred_locale,
            last_login_at=user.last_login_at,
        ),
    )


@router.post("/refresh", response_model=AuthResponse)
def refresh_session(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    settings = get_settings()
    raw_cookie = request.cookies.get(settings.refresh_cookie_name)
    if not raw_cookie:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token cookie missing.")

    token_hash = hash_refresh_token(raw_cookie)
    rt = db.scalar(
        select(RefreshToken).where(RefreshToken.token_hash == token_hash).with_for_update()
    )
    if not rt:
        _clear_refresh_cookie(response)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token.")

    now = utc_now()
    if rt.revoked_at is not None:
        # Replay of a previously rotated/revoked token: revoke the entire token family immediately.
        db.execute(
            update(RefreshToken)
            .where(RefreshToken.family_id == rt.family_id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        record_audit_log(
            db,
            organization_id=rt.organization_id,
            user_id=rt.user_id,
            action="auth.refresh_replay_detected",
            entity_type="refresh_token",
            entity_id=rt.id,
            details={"family_id": rt.family_id},
            ip_address=request.client.host if request.client else None,
        )
        db.commit()
        _clear_refresh_cookie(response)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token replay detected; session family revoked.",
        )

    if _as_utc(rt.expires_at) <= now:
        rt.revoked_at = now
        db.commit()
        _clear_refresh_cookie(response)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token expired.")

    user = db.get(User, rt.user_id)
    if not user or not user.is_active or user.organization_id != rt.organization_id:
        rt.revoked_at = now
        db.commit()
        _clear_refresh_cookie(response)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User inactive.")

    access, next_rt = _issue_session_tokens(db, user, response, request=request, family_id=rt.family_id)
    rt.revoked_at = now
    rt.replaced_by_id = next_rt.id
    db.commit()

    return AuthResponse(
        access_token=access,
        user=UserProfile(
            id=user.id,
            organization_id=user.organization_id,
            email=user.email,
            full_name=user.full_name,
            role=user.role,
            preferred_locale=user.preferred_locale,
            last_login_at=user.last_login_at,
        ),
    )


@router.post("/logout")
def logout_session(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    settings = get_settings()
    raw_cookie = request.cookies.get(settings.refresh_cookie_name)
    if raw_cookie:
        token_hash = hash_refresh_token(raw_cookie)
        rt = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == token_hash))
        if rt:
            db.execute(
                update(RefreshToken)
                .where(RefreshToken.family_id == rt.family_id, RefreshToken.revoked_at.is_(None))
                .values(revoked_at=utc_now())
            )
            db.commit()
    _clear_refresh_cookie(response)
    return {"status": "logged_out"}


@router.get("/me", response_model=UserProfile)
def get_me(current_user: CurrentUser = Depends(get_current_user)):
    return UserProfile(
        id=current_user.id,
        organization_id=current_user.organization_id,
        email=current_user.email,
        full_name=current_user.full_name,
        role=current_user.role,
        preferred_locale=current_user.preferred_locale,
    )
