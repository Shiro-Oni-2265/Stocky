import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from enum import Enum
from typing import Any

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

from packages.domain.config import get_settings

_ph = PasswordHasher(time_cost=2, memory_cost=65536, parallelism=2)


class UserRole(str, Enum):
    ORG_ADMIN = "org_admin"
    STORE_MANAGER = "store_manager"
    INVENTORY_STAFF = "inventory_staff"
    ANALYST = "analyst"


ROLE_HIERARCHY: dict[str, int] = {
    UserRole.ANALYST.value: 1,
    UserRole.INVENTORY_STAFF.value: 2,
    UserRole.STORE_MANAGER.value: 3,
    UserRole.ORG_ADMIN.value: 4,
}


def hash_password(password: str) -> str:
    return _ph.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    try:
        return _ph.verify(hashed_password, plain_password)
    except VerifyMismatchError:
        return False
    except Exception:
        return False


def create_access_token(
    subject: str,
    organization_id: str,
    role: str,
    expires_delta: timedelta | None = None,
) -> str:
    settings = get_settings()
    now = datetime.now(UTC)
    expire = now + (expires_delta or timedelta(minutes=settings.access_token_expire_minutes))
    payload: dict[str, Any] = {
        "sub": subject,
        "org_id": organization_id,
        "role": role,
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
        "type": "access",
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> dict[str, Any]:
    settings = get_settings()
    return jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])


def has_required_role(user_role: str, allowed_roles: tuple[str, ...] | list[str]) -> bool:
    if not allowed_roles:
        return True
    return user_role in allowed_roles


def hash_refresh_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def generate_refresh_token_pair() -> tuple[str, str]:
    raw = secrets.token_urlsafe(48)
    return raw, hash_refresh_token(raw)
