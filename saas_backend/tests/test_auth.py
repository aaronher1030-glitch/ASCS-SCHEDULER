"""
saas_backend/tests/test_auth.py
Unit tests for authentication endpoints.
"""


def test_register_new_user(client):
    """A new user can register successfully."""
    resp = client.post("/api/v1/auth/register", json={
        "username": "testuser@school.ph",
        "password": "securepassword",
        "role": "admin",
        "tenant_id": "test-tenant",
    })
    assert resp.status_code == 201
    data = resp.json()
    assert "id" in data
    assert "testuser@school.ph" in data["message"]


def test_register_duplicate_user(client):
    """Registering the same username twice returns 400."""
    payload = {
        "username": "duplicate@school.ph",
        "password": "pass1234",
        "role": "viewer",
        "tenant_id": "test-tenant",
    }
    client.post("/api/v1/auth/register", json=payload)
    resp = client.post("/api/v1/auth/register", json=payload)
    assert resp.status_code == 400
    assert "already registered" in resp.json()["detail"].lower()


def test_login_success(client, user_factory):
    """Valid credentials return a JWT access token and tenant."""
    user_factory("loginuser@school.ph", "mypassword", role="admin", tenant_id="test-tenant")
    resp = client.post("/api/v1/auth/token", data={
        "username": "loginuser@school.ph",
        "password": "mypassword",
    })
    assert resp.status_code == 200
    data = resp.json()
    assert data["access_token"]
    assert data["token_type"] == "bearer"
    assert data["role"] == "admin"
    assert data["tenant_id"] == "test-tenant"


def test_login_wrong_password(client):
    """Wrong password returns 401."""
    client.post("/api/v1/auth/register", json={
        "username": "wrongpass@school.ph",
        "password": "correctpass",
        "role": "viewer",
        "tenant_id": "test-tenant",
    })
    resp = client.post("/api/v1/auth/token", data={
        "username": "wrongpass@school.ph",
        "password": "wrongpass",
    })
    assert resp.status_code == 401


def test_me_endpoint(client, user_factory):
    """Authenticated user can retrieve their own profile."""
    user_factory("me@school.ph", "mepass", role="admin", tenant_id="test-tenant")
    token_resp = client.post("/api/v1/auth/token", data={
        "username": "me@school.ph",
        "password": "mepass",
    })
    token = token_resp.json()["access_token"]
    me_resp = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me_resp.status_code == 200
    data = me_resp.json()
    assert data["username"] == "me@school.ph"
    assert data["role"] == "admin"


def test_me_without_token(client):
    """Accessing /me without a token returns 401."""
    resp = client.get("/api/v1/auth/me")
    assert resp.status_code == 401


def test_health_endpoint(client):
    """Health check endpoint returns ok."""
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


def test_registration_cannot_grant_admin_or_foreign_tenant(client, db_session):
    from app.models.entities import User

    response = client.post("/api/v1/auth/register", json={
        "username": "safe@school.ph",
        "password": "safe-password",
        "role": "admin",
        "tenant_id": "foreign-tenant",
    })
    assert response.status_code == 201
    user = db_session.query(User).filter_by(username="safe@school.ph").one()
    assert user.role == "viewer"
    assert user.tenant_id == "default-tenant"


def test_registration_can_be_disabled(client, monkeypatch):
    monkeypatch.setenv("ALLOW_REGISTRATION", "false")
    response = client.post("/api/v1/auth/register", json={
        "username": "blocked@school.ph",
        "password": "safe-password",
    })
    assert response.status_code == 403


def test_login_returns_tenant_id(client, user_factory):
    user_factory("tenant@school.ph", "tenant-password", role="viewer", tenant_id="tenant-a")
    response = client.post("/api/v1/auth/token", data={
        "username": "tenant@school.ph",
        "password": "tenant-password",
    })
    assert response.status_code == 200
    assert response.json()["tenant_id"] == "tenant-a"


def test_default_tenant_bypass_is_removed(client, user_factory):
    user_factory("isolated@school.ph", "isolated-password", role="viewer", tenant_id="tenant-a")
    token = client.post("/api/v1/auth/token", data={
        "username": "isolated@school.ph",
        "password": "isolated-password",
    }).json()["access_token"]
    response = client.get(
        "/api/v1/faculty?tenant_id=default-tenant",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 403


def test_demo_auth_accepts_any_credentials(client, monkeypatch):
    """Demo mode signs in an unknown account with any username/password."""
    monkeypatch.setenv("DEMO_AUTH", "true")
    response = client.post("/api/v1/auth/token", data={
        "username": "anyone@example.com",
        "password": "not-a-real-password",
    })
    assert response.status_code == 200
    data = response.json()
    assert data["username"] == "anyone@example.com"
    assert data["role"] == "admin"
    assert data["access_token"]

    me = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {data['access_token']}"},
    )
    assert me.status_code == 200


def test_demo_auth_ignores_wrong_password_for_existing_user(client, user_factory, monkeypatch):
    """Demo mode lets an existing account in even with a wrong password."""
    monkeypatch.setenv("DEMO_AUTH", "true")
    user_factory("existing@school.ph", "right-password", role="viewer", tenant_id="tenant-a")

    response = client.post("/api/v1/auth/token", data={
        "username": "existing@school.ph",
        "password": "wrong-password",
    })
    assert response.status_code == 200
    data = response.json()
    assert data["role"] == "viewer"
    assert data["tenant_id"] == "tenant-a"
