from packages.domain.config import get_settings


def test_health_and_readiness(client):
    r1 = client.get("/api/v1/health")
    assert r1.status_code == 200
    assert r1.json()["status"] == "ok"

    r2 = client.get("/api/v1/health/ready")
    assert r2.status_code == 200
    assert r2.json()["database"] == "connected"

    r3 = client.get("/metrics")
    assert r3.status_code == 200
    assert "stocky_http_requests_total" in r3.text


def test_register_login_and_rbac_enforcement(client):
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "organization_name": "Alpha Grocery",
            "business_type": "grocery",
            "full_name": "Nguyen Van A",
            "email": "alpha@example.com",
            "password": "Password123!",
            "preferred_locale": "vi",
            "store_name": "Q1 Store",
        },
    )
    assert reg.status_code == 201, reg.text
    data = reg.json()
    token = data["access_token"]
    assert data["user"]["role"] == "org_admin"

    # Unauthenticated request rejected
    unauth = client.get("/api/v1/organizations/current")
    assert unauth.status_code == 401

    headers = {"Authorization": f"Bearer {token}"}
    me = client.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["email"] == "alpha@example.com"

    # Admin creates an analyst user
    create_analyst = client.post(
        "/api/v1/organizations/users",
        headers=headers,
        json={
            "email": "analyst@example.com",
            "full_name": "Analyst User",
            "password": "Password123!",
            "role": "analyst",
        },
    )
    assert create_analyst.status_code == 201

    analyst_login = client.post(
        "/api/v1/auth/login",
        json={"email": "analyst@example.com", "password": "Password123!"},
    )
    assert analyst_login.status_code == 200
    analyst_headers = {"Authorization": f"Bearer {analyst_login.json()['access_token']}"}

    # Analyst cannot update organization settings
    forbidden = client.patch(
        "/api/v1/organizations/current",
        headers=analyst_headers,
        json={"name": "Hacked Org"},
    )
    assert forbidden.status_code == 403


def test_demo_login_disabled_in_production(client, monkeypatch):
    get_settings.cache_clear()
    monkeypatch.setenv("APP_ENV", "production")
    # Exercise demo authorization with an otherwise valid production config.
    monkeypatch.setenv("JWT_SECRET", "production-test-secret-with-at-least-32-characters")
    get_settings.cache_clear()
    try:
        res = client.post("/api/v1/auth/demo-login", json={"role": "org_admin"})
        assert res.status_code == 403
    finally:
        monkeypatch.setenv("APP_ENV", "test")
        get_settings.cache_clear()
