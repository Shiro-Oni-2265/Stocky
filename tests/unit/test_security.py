from datetime import timedelta

import pytest
from pydantic import ValidationError

from packages.domain.config import Settings
from packages.domain.security import (
    UserRole,
    create_access_token,
    decode_access_token,
    has_required_role,
    hash_password,
    verify_password,
)


def test_password_hashing_and_verification():
    hashed = hash_password("Sup3rS3cur3!Pass")
    assert hashed != "Sup3rS3cur3!Pass"
    assert verify_password("Sup3rS3cur3!Pass", hashed) is True
    assert verify_password("wrong-password", hashed) is False


def test_jwt_token_roundtrip():
    token = create_access_token(
        subject="user-123",
        organization_id="org-456",
        role=UserRole.STORE_MANAGER.value,
        expires_delta=timedelta(minutes=30),
    )
    decoded = decode_access_token(token)
    assert decoded["sub"] == "user-123"
    assert decoded["org_id"] == "org-456"
    assert decoded["role"] == "store_manager"


def test_rbac_role_checks():
    assert has_required_role("org_admin", ("org_admin", "store_manager")) is True
    assert has_required_role("analyst", ("org_admin", "store_manager")) is False
    assert has_required_role("inventory_staff", ("inventory_staff", "store_manager")) is True


@pytest.mark.parametrize("secret", ["", "short", "dev-only-insecure-secret-change-in-production-32chars"])
def test_production_rejects_unsafe_jwt_secret(secret):
    with pytest.raises(ValidationError, match="JWT secret"):
        Settings(_env_file=None, app_env="production", jwt_secret=secret)


def test_production_accepts_explicit_secret_and_blocks_demo():
    settings = Settings(_env_file=None, app_env="production", jwt_secret="a-specific-deployment-secret-with-32-plus-characters")
    assert settings.is_demo_auth_allowed is False
