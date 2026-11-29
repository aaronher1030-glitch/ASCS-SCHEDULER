# Cloudflare Pages + Render + Neon Backend Integration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Connect the live Cloudflare Pages frontend to the existing FastAPI/OR-Tools backend on Render with persistent Neon PostgreSQL data and a securely bootstrapped BSANHS demo administrator.

**Architecture:** The browser calls the Render API directly using a build-time `NEXT_PUBLIC_API_URL`; FastAPI enforces JWT roles and strict tenant isolation; Neon stores persistent PostgreSQL data. Render runs Alembic migrations before one Uvicorn process, while a separate one-time local command creates the administrator and seeds the demo dataset.

**Tech Stack:** Next.js 16 static export, Cloudflare Pages/Wrangler, FastAPI, SQLAlchemy, Alembic, PostgreSQL/Neon, OR-Tools CP-SAT, Docker, Render, pytest, TypeScript, Node.js test runner.

**Spec:** `docs/superpowers/specs/2026-11-29-cloudflare-backend-integration-design.md`

## Global Constraints

- Do not upgrade Cloudflare or enable Cloudflare Containers.
- Use Cloudflare Pages for the frontend, Render for the API, and Neon for PostgreSQL.
- Use a generated strong initial administrator password. Do not commit or log the password or JWT secret.
- Seed the official BSANHS demo dataset and one administrator for `default-tenant`.
- Render may sleep after inactivity; the first request after sleep may be slow.
- Render's filesystem is ephemeral. Persistent state belongs in Neon.
- Solver and evaluation jobs remain in process and may be interrupted by a Render restart.
- No custom domain, durable job queue, paid infrastructure, or Cloudflare backend rewrite is included.
- Production startup requires `ENVIRONMENT=production`, `DATABASE_URL`, a non-fallback `SECRET_KEY`, `ALLOW_REGISTRATION=false`, and CORS containing `https://aquinianschedule.pages.dev`.
- Do not create git commits or push to a remote unless the user explicitly authorizes the exact commit and push scope.
- Do not run a destructive reseed against a populated production tenant.
- Run the DepEd curriculum/schedule verifier after every solver output and before persisting generated entries.

---

## File Structure

### Backend production configuration and startup

- Create `saas_backend/app/core/config.py` — environment validation, secret lookup, registration flag.
- Modify `saas_backend/app/core/security.py` — consume validated secret configuration.
- Modify `saas_backend/app/main.py` — production-safe database bootstrap and CORS parsing.
- Create `saas_backend/scripts/start_production.py` — validate, migrate, then exec Uvicorn.
- Create `saas_backend/requirements-prod.txt` — runtime-only dependencies.
- Modify `saas_backend/Dockerfile` — use production requirements and startup script.
- Create `saas_backend/.dockerignore` — exclude local databases, tests, caches, and secrets.
- Modify `saas_backend/.env.example` — document required production variables without secret values.

### Authentication, tenant isolation, and route security

- Modify `saas_backend/app/core/auth.py` — remove the unconditional tenant bypass.
- Modify `saas_backend/app/api/routes_auth.py` — disable registration by configuration, prevent privilege escalation, return `tenant_id`.
- Modify `saas_backend/tests/conftest.py` — add direct user and auth-header fixtures.
- Modify `saas_backend/tests/test_auth.py`, `test_faculty.py`, `test_schedule_entries.py`, `test_demo_seed.py` — stop relying on public registration to create administrators.
- Modify `saas_backend/app/api/routes_imports.py`, `routes_reports.py`, `routes_conflicts.py`, `routes_ai.py`, `routes_demo.py` — require authentication and tenant access.
- Create `saas_backend/tests/test_route_security.py` — prove unprotected routes now reject anonymous requests.

### One-time production bootstrap

- Create `saas_backend/app/services/bootstrap.py` — idempotent, non-destructive bootstrap logic.
- Create `saas_backend/scripts/bootstrap_production.py` — environment-only CLI wrapper.
- Create `saas_backend/tests/test_bootstrap.py` — prove refusal conditions and non-secret output data.

### Solver compliance

- Modify `saas_backend/app/services/build_jobs.py` — run curriculum verification before entry persistence and expose results.
- Create `saas_backend/tests/test_build_compliance.py` — prove the verifier receives exact section requirements and detects hard-block violations.

### Frontend integration

- Modify `saas_frontend/lib/api.ts` — normalize the API origin.
- Create `saas_frontend/lib/tenant.ts` — read the authenticated tenant and registration flag safely.
- Modify `saas_frontend/pages/login.tsx` — hide registration in production and store `tenant_id`.
- Modify `saas_frontend/pages/build.tsx`, `pages/evaluate.tsx`, `pages/manage/faculty.tsx`, `pages/manage/rooms.tsx`, `pages/manage/subjects.tsx` — use the authenticated tenant.
- Modify `saas_frontend/pages/index.tsx` — call the actual SF-7 endpoint.
- Create `saas_frontend/test/tenant.test.ts` — Node-based tests for tenant and registration helpers.
- Modify `saas_frontend/package.json` — add the frontend test command.

---

### Task 1: Add production configuration validation

**Files:**
- Create: `saas_backend/app/core/config.py`
- Modify: `saas_backend/app/core/security.py:18-20`
- Modify: `saas_backend/.env.example`
- Test: `saas_backend/tests/test_config.py`

**Interfaces:**
- Consumes: process environment only.
- Produces: `ConfigurationError`, `DEV_SECRET_KEY`, `get_secret_key() -> str`, `registration_enabled() -> bool`, `validate_production_config() -> None`.

- [ ] **Step 1: Write failing configuration tests**

```python
import os

import pytest

from app.core.config import (
    ConfigurationError,
    DEV_SECRET_KEY,
    get_secret_key,
    registration_enabled,
    validate_production_config,
)


def test_development_uses_default_secret(monkeypatch):
    monkeypatch.delenv("SECRET_KEY", raising=False)
    monkeypatch.setenv("ENVIRONMENT", "development")
    assert get_secret_key() == DEV_SECRET_KEY


def test_production_requires_real_secret(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("SECRET_KEY", DEV_SECRET_KEY)
    with pytest.raises(ConfigurationError, match="SECRET_KEY"):
        get_secret_key()


def test_production_config_requires_database_cors_and_disabled_registration(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("SECRET_KEY", "x" * 48)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("ALLOW_REGISTRATION", "true")
    monkeypatch.setenv("CORS_ORIGINS", "http://localhost:6767")
    with pytest.raises(ConfigurationError) as exc:
        validate_production_config()
    message = str(exc.value)
    assert "DATABASE_URL" in message
    assert "ALLOW_REGISTRATION" in message
    assert "CORS_ORIGINS" in message


def test_registration_defaults_off_in_production(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.delenv("ALLOW_REGISTRATION", raising=False)
    assert registration_enabled() is False
```

- [ ] **Step 2: Run the tests and verify failure**

Run: `python -m pytest saas_backend/tests/test_config.py -q`
Expected: FAIL because `app.core.config` does not exist.

- [ ] **Step 3: Implement the configuration module**

```python
# saas_backend/app/core/config.py
import os

DEV_SECRET_KEY = "changeme-in-production-use-a-long-random-string"
PRODUCTION_ORIGIN = "https://aquinianschedule.pages.dev"


class ConfigurationError(RuntimeError):
    pass


def get_secret_key() -> str:
    secret = os.getenv("SECRET_KEY", DEV_SECRET_KEY)
    if os.getenv("ENVIRONMENT", "development") == "production":
        if not secret or secret == DEV_SECRET_KEY:
            raise ConfigurationError("SECRET_KEY must be set to a non-fallback value in production.")
    return secret


def registration_enabled() -> bool:
    value = os.getenv("ALLOW_REGISTRATION")
    if value is not None:
        return value.strip().lower() == "true"
    return os.getenv("ENVIRONMENT", "development") != "production"


def validate_production_config() -> None:
    if os.getenv("ENVIRONMENT", "development") != "production":
        return

    errors: list[str] = []
    if not os.getenv("DATABASE_URL"):
        errors.append("DATABASE_URL is required in production.")

    try:
        get_secret_key()
    except ConfigurationError as exc:
        errors.append(str(exc))

    if registration_enabled():
        errors.append("ALLOW_REGISTRATION must be false in production.")

    origins = {origin.strip() for origin in os.getenv("CORS_ORIGINS", "").split(",") if origin.strip()}
    if PRODUCTION_ORIGIN not in origins:
        errors.append(f"CORS_ORIGINS must include {PRODUCTION_ORIGIN}.")

    if errors:
        raise ConfigurationError(" ".join(errors))
```

- [ ] **Step 4: Use the configuration module in security utilities**

Replace the `SECRET_KEY` assignment in `saas_backend/app/core/security.py` with:

```python
from app.core.config import get_secret_key

SECRET_KEY: str = get_secret_key()
```

- [ ] **Step 5: Update the environment example**

Replace the secret/CORS section in `saas_backend/.env.example` with:

```dotenv
# Runtime
ENVIRONMENT=development
DATABASE_URL=postgresql+psycopg2://USER:PASSWORD@HOST/DATABASE?sslmode=require

# Authentication
SECRET_KEY=replace-with-a-long-random-value
ALLOW_REGISTRATION=true
ACCESS_TOKEN_EXPIRE_MINUTES=480

# CORS
CORS_ORIGINS=http://localhost:6767,http://localhost:3000,http://localhost:8501

# One-time production bootstrap (run locally, never commit real values)
BOOTSTRAP_ADMIN_USERNAME=admin@deped.gov.ph
BOOTSTRAP_ADMIN_PASSWORD=
BOOTSTRAP_TENANT_ID=default-tenant
```

- [ ] **Step 6: Run configuration and existing auth tests**

Run: `python -m pytest saas_backend/tests/test_config.py saas_backend/tests/test_auth.py -q`
Expected: PASS.

---

### Task 2: Harden registration, token responses, and tenant isolation

**Files:**
- Modify: `saas_backend/app/core/auth.py:29-40`
- Modify: `saas_backend/app/api/routes_auth.py:28-34,36-41,73-88,107-114`
- Modify: `saas_backend/tests/conftest.py`
- Modify: `saas_backend/tests/test_auth.py`
- Modify: `saas_backend/tests/test_faculty.py:9-22`
- Modify: `saas_backend/tests/test_schedule_entries.py:9-22`
- Modify: `saas_backend/tests/test_demo_seed.py:9-22`
- Test: `saas_backend/tests/test_auth.py`

**Interfaces:**
- Consumes: `registration_enabled()` from Task 1.
- Produces: `TokenResponse.tenant_id`, strict `require_tenant_access`, pytest fixtures `user_factory` and `auth_header`.

- [ ] **Step 1: Add failing auth and tenant tests**

Append to `saas_backend/tests/test_auth.py`:

```python
def test_registration_cannot_grant_admin_or_foreign_tenant(client, db_session):
    response = client.post("/api/v1/auth/register", json={
        "username": "safe@school.ph",
        "password": "safe-password",
        "role": "admin",
        "tenant_id": "foreign-tenant",
    })
    assert response.status_code == 201
    from app.models.entities import User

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
```

- [ ] **Step 2: Run the new tests and verify failure**

Run: `python -m pytest saas_backend/tests/test_auth.py -q`
Expected: FAIL because registration still accepts role/tenant, the token lacks `tenant_id`, and the default-tenant bypass remains.

- [ ] **Step 3: Add direct test-user fixtures**

Add these imports and fixtures to `saas_backend/tests/conftest.py`:

```python
from app.core.security import hash_password
from app.models.entities import User


@pytest.fixture()
def user_factory(db_session):
    def create(username: str, password: str, role: str = "viewer", tenant_id: str = "default-tenant"):
        user = User(
            username=username,
            hashed_password=hash_password(password),
            role=role,
            tenant_id=tenant_id,
        )
        db_session.add(user)
        db_session.commit()
        db_session.refresh(user)
        return user

    return create


@pytest.fixture()
def auth_header(client, user_factory):
    def create(username: str, password: str, role: str = "viewer", tenant_id: str = "default-tenant"):
        user_factory(username, password, role=role, tenant_id=tenant_id)
        response = client.post("/api/v1/auth/token", data={
            "username": username,
            "password": password,
        })
        assert response.status_code == 200
        return {"Authorization": f"Bearer {response.json()['access_token']}"}

    return create
```

- [ ] **Step 4: Remove the tenant bypass**

Replace `require_tenant_access` in `saas_backend/app/core/auth.py` with:

```python
def require_tenant_access(
    user: User = Depends(get_current_user),
    tenant_id: Optional[str] = Query(None),
) -> str:
    """Dependency enforcing tenant isolation."""
    effective_tenant = tenant_id if tenant_id is not None else user.tenant_id
    if user.tenant_id != "admin" and effective_tenant != user.tenant_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Tenant access mismatch",
        )
    return effective_tenant
```

- [ ] **Step 5: Harden registration and return the tenant**

In `saas_backend/app/api/routes_auth.py`, add:

```python
from app.core.config import registration_enabled
```

Replace `RegisterRequest` and `TokenResponse` with:

```python
class RegisterRequest(BaseModel):
    username: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: str
    username: str
    tenant_id: str
```

Replace the registration endpoint with:

```python
@router.post("/auth/register", status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, db: Session = Depends(get_db)):
    """Register a viewer account when registration is explicitly enabled."""
    if not registration_enabled():
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Registration is disabled.")

    existing = db.query(User).filter(User.username == payload.username).first()
    if existing:
        raise HTTPException(status_code=400, detail="Username already registered")

    user = User(
        username=payload.username,
        hashed_password=hash_password(payload.password),
        role="viewer",
        tenant_id="default-tenant",
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return {"message": f"User '{user.username}' created successfully", "id": user.id}
```

Add `tenant_id=user.tenant_id` to the `TokenResponse(...)` returned by login.

- [ ] **Step 6: Migrate existing tests away from public admin registration**

In `test_auth.py`, replace the setup portions of `test_login_success` and `test_me_endpoint` with direct fixture calls:

```python
def test_login_success(client, user_factory):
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


def test_me_endpoint(client, user_factory):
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
    assert data["tenant_id"] == "test-tenant"
```

In `test_faculty.py`, `test_schedule_entries.py`, and `test_demo_seed.py`, delete each local `_auth_header` function, add `auth_header` to every test function that used it, and replace calls with:

```python
headers = auth_header(
    "fac_admin@school.ph",
    "facpass123",
    role="admin",
    tenant_id="test-tenant",
)
```

Use `sched_admin@school.ph` / `schedpass123` / `test-tenant` in the schedule tests and `demo_admin@deped.gov.ph` / `demopassword123` / `demo-test-tenant` in the demo tests.

- [ ] **Step 7: Run auth and dependent tests**

Run: `python -m pytest saas_backend/tests/test_auth.py saas_backend/tests/test_faculty.py saas_backend/tests/test_schedule_entries.py saas_backend/tests/test_demo_seed.py -q`
Expected: PASS.

---

### Task 3: Protect remaining API routes and enforce tenant-scoped reports/conflicts

**Files:**
- Modify: `saas_backend/app/api/routes_imports.py`
- Modify: `saas_backend/app/api/routes_reports.py`
- Modify: `saas_backend/app/api/routes_conflicts.py`
- Modify: `saas_backend/app/api/routes_ai.py`
- Modify: `saas_backend/app/api/routes_demo.py:98-127`
- Test: `saas_backend/tests/test_route_security.py`

**Interfaces:**
- Consumes: `require_roles`, `require_tenant_access`, `User` from Task 2.
- Produces: authenticated import/report/conflict/AI/PDF-import routes; report and conflict queries scoped to the authenticated tenant.

- [ ] **Step 1: Write failing anonymous-access tests**

```python
import pytest


@pytest.mark.parametrize(
    "method,path,kwargs",
    [
        ("get", "/api/v1/conflicts", {}),
        ("get", "/api/v1/reports/teacher-load", {}),
        ("post", "/api/v1/chat", {"json": {"message": "hello"}}),
        (
            "post",
            "/api/v1/imports/faculty",
            {"files": {"file": ("faculty.csv", b"name,department,employment_type\nA,General,Full-time\n")}},
        ),
        ("post", "/api/v1/demo/import-pdf", {"params": {"preset": "grade10"}}),
    ],
)
def test_protected_routes_reject_anonymous_requests(client, method, path, kwargs):
    response = getattr(client, method)(path, **kwargs)
    assert response.status_code == 401
```

- [ ] **Step 2: Run the tests and verify failure**

Run: `python -m pytest saas_backend/tests/test_route_security.py -q`
Expected: FAIL for routes that currently return data or validation errors without authentication.

- [ ] **Step 3: Protect CSV imports**

In `routes_imports.py`, add:

```python
from app.core.auth import require_roles, require_tenant_access
from app.models.entities import User
```

Add these parameters to all four import endpoints:

```python
    _: User = Depends(require_roles("admin", "scheduler", "registrar")),
    tenant_id: str = Depends(require_tenant_access),
```

The tenant value is intentionally unused; the dependency still enforces authentication and isolation.

- [ ] **Step 4: Protect and scope reports**

In `routes_reports.py`, add the auth imports and replace the `tenant_id: str = Query(default="default-tenant")` parameter on both endpoints with:

```python
    _: User = Depends(require_roles("admin", "scheduler", "registrar", "viewer")),
    tenant_id: str = Depends(require_tenant_access),
```

Keep `Query` for the remaining report filters. The teacher-load response now returns the authenticated tenant.

- [ ] **Step 5: Protect and scope conflict routes**

In `routes_conflicts.py`, add the auth imports. Add the same read-role and tenant dependencies to `list_conflicts`. Add admin/scheduler write-role and tenant dependencies to `resolve_conflict` and `delete_conflict`. Change every conflict lookup to include `ConflictLog.tenant_id == tenant_id`; return `404` when the record is absent in that tenant.

- [ ] **Step 6: Protect AI routes and validate payload tenants**

In `routes_ai.py`, add the auth imports. Add read-role and tenant dependencies to both endpoints. In `ai_chat`, reject a payload tenant mismatch with `403` before building context. Apply the same mismatch check to `interpret_request` even though it does not query the database.

- [ ] **Step 7: Protect PDF import while keeping static presets public**

In `routes_demo.py`, add auth imports and the admin/scheduler/registrar plus tenant dependencies to `import_schedule_pdf`. Leave `get_bsanhs_metadata` and `get_pdf_presets` public.

- [ ] **Step 8: Run route-security and existing tests**

Run: `python -m pytest saas_backend/tests/test_route_security.py saas_backend/tests/test_auth.py saas_backend/tests/test_faculty.py -q`
Expected: PASS.

---

### Task 4: Add production migrations, startup validation, and a slim Docker image

**Files:**
- Create: `saas_backend/scripts/start_production.py`
- Create: `saas_backend/requirements-prod.txt`
- Create: `saas_backend/.dockerignore`
- Modify: `saas_backend/app/main.py:17-26,38-49`
- Modify: `saas_backend/Dockerfile`
- Test: `saas_backend/tests/test_production_startup.py`

**Interfaces:**
- Consumes: `validate_production_config()` from Task 1.
- Produces: `start_production.main()`, production image startup that migrates before Uvicorn.

- [ ] **Step 1: Write a failing startup-order test**

```python
from scripts import start_production


def test_startup_validates_migrates_then_execs(monkeypatch):
    events = []
    monkeypatch.setattr(start_production, "validate_production_config", lambda: events.append("validate"))
    monkeypatch.setattr(start_production.command, "upgrade", lambda config, revision: events.append("migrate"))
    monkeypatch.setattr(start_production.os, "execvp", lambda file, args: events.append(("exec", file, args)))

    start_production.main()

    assert events[0] == "validate"
    assert events[1] == "migrate"
    assert events[2][0] == "exec"
    assert events[2][1] == "uvicorn"
    assert "app.main:app" in events[2][2]
```

- [ ] **Step 2: Run the test and verify failure**

Run: `python -m pytest saas_backend/tests/test_production_startup.py -q`
Expected: FAIL because the startup script does not exist.

- [ ] **Step 3: Implement the production startup script**

```python
# saas_backend/scripts/start_production.py
import os

from alembic import command
from alembic.config import Config

from app.core.config import validate_production_config


def main() -> None:
    validate_production_config()
    config = Config("alembic.ini")
    command.upgrade(config, "head")
    port = os.getenv("PORT", "8000")
    os.execvp(
        "uvicorn",
        ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", port],
    )


if __name__ == "__main__":
    main()
```

Create `saas_backend/scripts/__init__.py` as an empty file so the test import works.

- [ ] **Step 4: Disable desktop schema bootstrap in production**

Replace the unconditional database bootstrap in `app/main.py` with:

```python
if os.getenv("ENVIRONMENT", "development") != "production":
    Base.metadata.create_all(bind=engine)
    from app.db.schema_sync import sync_schema
    sync_schema(engine)
```

Normalize CORS origins:

```python
ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        "CORS_ORIGINS",
        "http://localhost:6767,http://localhost:3000,http://localhost:8501",
    ).split(",")
    if origin.strip()
]
```

- [ ] **Step 5: Add production requirements**

```text
fastapi
uvicorn[standard]
pydantic
python-multipart
sqlalchemy
alembic
psycopg2-binary
python-jose[cryptography]
passlib[bcrypt]
ortools
pandas
openpyxl
fpdf2
```

- [ ] **Step 6: Add Docker exclusions**

```text
__pycache__/
*.py[cod]
.env
*.db
tests/
.pytest_cache/
```

- [ ] **Step 7: Update the Dockerfile**

```dockerfile
FROM python:3.11-slim

WORKDIR /app

COPY requirements-prod.txt .
RUN pip install --no-cache-dir -r requirements-prod.txt

COPY . .

CMD ["python", "scripts/start_production.py"]
```

- [ ] **Step 8: Run startup and auth tests**

Run: `python -m pytest saas_backend/tests/test_production_startup.py saas_backend/tests/test_config.py saas_backend/tests/test_auth.py -q`
Expected: PASS.

---

### Task 5: Add the one-time production bootstrap command

**Files:**
- Create: `saas_backend/app/services/bootstrap.py`
- Create: `saas_backend/scripts/bootstrap_production.py`
- Test: `saas_backend/tests/test_bootstrap.py`

**Interfaces:**
- Consumes: `Session`, `User`, tenant models, `hash_password`, `seed_bsanhs_data`.
- Produces: `BootstrapError`, `bootstrap_demo(db, username, password, tenant_id) -> dict`, environment-only CLI.

- [ ] **Step 1: Write failing bootstrap tests**

```python
import pytest

from app.core.security import hash_password
from app.models.entities import Faculty, User
from app.services import bootstrap


def test_bootstrap_creates_admin_and_returns_counts(db_session, monkeypatch):
    monkeypatch.setattr(
        bootstrap,
        "seed_bsanhs_data",
        lambda db, tenant_id, clear_existing, grade_level: {
            "sections_count": 30,
            "faculty_count": 40,
            "rooms_count": 20,
            "schedule_entries_count": 1113,
        },
    )
    result = bootstrap.bootstrap_demo(
        db_session,
        username="admin@deped.gov.ph",
        password="generated-password",
        tenant_id="default-tenant",
    )
    user = db_session.query(User).filter_by(username="admin@deped.gov.ph").one()
    assert user.role == "admin"
    assert user.tenant_id == "default-tenant"
    assert result["schedule_entries_count"] == 1113
    assert "generated-password" not in str(result)


def test_bootstrap_refuses_existing_admin(db_session):
    db_session.add(User(
        username="admin@deped.gov.ph",
        hashed_password=hash_password("existing"),
        role="admin",
        tenant_id="default-tenant",
    ))
    db_session.commit()
    with pytest.raises(bootstrap.BootstrapError, match="already exists"):
        bootstrap.bootstrap_demo(db_session, "admin@deped.gov.ph", "new", "default-tenant")


def test_bootstrap_refuses_populated_tenant(db_session):
    db_session.add(Faculty(name="Existing", department="General", employment_type="Full-time", tenant_id="default-tenant"))
    db_session.commit()
    with pytest.raises(bootstrap.BootstrapError, match="already contains data"):
        bootstrap.bootstrap_demo(db_session, "admin@deped.gov.ph", "new", "default-tenant")
```

- [ ] **Step 2: Run the tests and verify failure**

Run: `python -m pytest saas_backend/tests/test_bootstrap.py -q`
Expected: FAIL because the bootstrap service does not exist.

- [ ] **Step 3: Implement the bootstrap service**

```python
# saas_backend/app/services/bootstrap.py
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models.entities import Faculty, Room, ScheduleEntry, Section, Subject, User
from app.services.seeder_bsanhs import seed_bsanhs_data


class BootstrapError(RuntimeError):
    pass


def bootstrap_demo(db: Session, username: str, password: str, tenant_id: str) -> dict:
    if not username or not password or not tenant_id:
        raise BootstrapError("Username, password, and tenant_id are required.")
    if db.query(User).filter(User.username == username).first():
        raise BootstrapError(f"Administrator '{username}' already exists.")

    tenant_models = (Faculty, Room, Subject, Section, ScheduleEntry)
    if any(db.query(model).filter(model.tenant_id == tenant_id).first() for model in tenant_models):
        raise BootstrapError(f"Tenant '{tenant_id}' already contains data; refusing destructive reseed.")

    db.add(User(
        username=username,
        hashed_password=hash_password(password),
        role="admin",
        tenant_id=tenant_id,
    ))
    db.commit()

    result = seed_bsanhs_data(db, tenant_id=tenant_id, clear_existing=True, grade_level="Grade 10")
    return {"username": username, "tenant_id": tenant_id, **result}
```

- [ ] **Step 4: Implement the environment-only CLI**

```python
# saas_backend/scripts/bootstrap_production.py
import json
import os

from app.db.database import SessionLocal
from app.services.bootstrap import BootstrapError, bootstrap_demo


def main() -> None:
    database_url = os.getenv("DATABASE_URL", "")
    if not database_url.startswith(("postgresql://", "postgresql+psycopg2://")):
        raise SystemExit("DATABASE_URL must be a PostgreSQL connection string.")

    username = os.getenv("BOOTSTRAP_ADMIN_USERNAME", "")
    password = os.getenv("BOOTSTRAP_ADMIN_PASSWORD", "")
    tenant_id = os.getenv("BOOTSTRAP_TENANT_ID", "")
    if not username or not password or not tenant_id:
        raise SystemExit("BOOTSTRAP_ADMIN_USERNAME, BOOTSTRAP_ADMIN_PASSWORD, and BOOTSTRAP_TENANT_ID are required.")

    with SessionLocal() as db:
        try:
            result = bootstrap_demo(db, username, password, tenant_id)
        except BootstrapError as exc:
            raise SystemExit(str(exc)) from exc

    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
```

- [ ] **Step 5: Run bootstrap tests**

Run: `python -m pytest saas_backend/tests/test_bootstrap.py -q`
Expected: PASS.

---

### Task 6: Make the frontend tenant-aware and hide production registration

**Files:**
- Modify: `saas_frontend/lib/api.ts:1-2`
- Create: `saas_frontend/lib/tenant.ts`
- Modify: `saas_frontend/pages/login.tsx`
- Modify: `saas_frontend/pages/build.tsx:3,114-116`
- Modify: `saas_frontend/pages/evaluate.tsx:3,99-101`
- Modify: `saas_frontend/pages/manage/faculty.tsx:3,24`
- Modify: `saas_frontend/pages/manage/rooms.tsx:3,24`
- Modify: `saas_frontend/pages/manage/subjects.tsx:3,26`
- Modify: `saas_frontend/pages/index.tsx:21,100-103`
- Create: `saas_frontend/test/tenant.test.ts`
- Modify: `saas_frontend/package.json:7-12`
- Modify: `saas_frontend/tsconfig.json:5-20`

**Interfaces:**
- Consumes: `tenant_id` returned by Task 2.
- Produces: `getTenantId(storage?) -> string`, `registrationEnabled(value?) -> boolean`, frontend requests using the authenticated tenant.

- [ ] **Step 1: Write failing frontend helper tests**

```typescript
import test from 'node:test';
import assert from 'node:assert/strict';

import { getTenantId, registrationEnabled } from '../lib/tenant.ts';

function storageWith(value: string | null): Pick<Storage, 'getItem'> {
  return { getItem: () => value };
}

test('reads tenant from the stored user', () => {
  const storage = storageWith(JSON.stringify({ username: 'admin', role: 'admin', tenant_id: 'tenant-a' }));
  assert.equal(getTenantId(storage), 'tenant-a');
});

test('falls back safely for missing or malformed users', () => {
  assert.equal(getTenantId(storageWith(null)), 'default-tenant');
  assert.equal(getTenantId(storageWith('{bad json')), 'default-tenant');
});

test('registration is enabled only by an explicit true value', () => {
  assert.equal(registrationEnabled('true'), true);
  assert.equal(registrationEnabled('false'), false);
  assert.equal(registrationEnabled(''), false);
});
```

- [ ] **Step 2: Run the tests and verify failure**

Run from `saas_frontend`: `npm test`
Expected: FAIL because the helper and test script do not exist.

- [ ] **Step 3: Implement the helper and normalize the API origin**

```typescript
// saas_frontend/lib/tenant.ts
export interface StoredUser {
  username?: string;
  role?: string;
  tenant_id?: string;
}

function browserStorage(): Pick<Storage, 'getItem'> | undefined {
  return typeof window === 'undefined' ? undefined : window.localStorage;
}

export function getTenantId(storage: Pick<Storage, 'getItem'> | undefined = browserStorage()): string {
  if (!storage) return 'default-tenant';
  try {
    const raw = storage.getItem('ascs_user');
    if (!raw) return 'default-tenant';
    const user = JSON.parse(raw) as StoredUser;
    return typeof user.tenant_id === 'string' && user.tenant_id ? user.tenant_id : 'default-tenant';
  } catch {
    return 'default-tenant';
  }
}

export function registrationEnabled(value: string | undefined = process.env.NEXT_PUBLIC_ALLOW_REGISTRATION): boolean {
  return value === 'true';
}
```

Change the first line of `saas_frontend/lib/api.ts` to:

```typescript
const API_ORIGIN = (process.env.NEXT_PUBLIC_API_URL ?? '').replace(/\/$/, '');
```

- [ ] **Step 4: Update login behavior**

In `login.tsx`, import `registrationEnabled` from `../lib/tenant`. Compute:

```typescript
const allowRegistration = registrationEnabled();
```

Store the tenant after login:

```typescript
localStorage.setItem('ascs_user', JSON.stringify({
  username: data.username,
  role: data.role,
  tenant_id: data.tenant_id,
}));
```

Remove `role` and `tenant_id` from the registration request body. Render `styles.tabRow` only when `allowRegistration` is true. Keep the submit label as `Sign In` whenever registration is hidden.

- [ ] **Step 5: Replace hardcoded tenant IDs**

In `build.tsx` and `evaluate.tsx`, import `getTenantId` directly from `../lib/tenant` and replace `'default-tenant'` with `getTenantId()`.

In `manage/faculty.tsx`, `manage/rooms.tsx`, and `manage/subjects.tsx`, import `getTenantId` from `../../lib/tenant` and replace `'local-tenant'` with `getTenantId()`.

- [ ] **Step 6: Fix the SF-7 request path**

In `pages/index.tsx`, replace:

```typescript
const url = `${getApiOrigin()}/api/v1/reports/sf7/excel`;
```

with:

```typescript
const url = `${getApiOrigin()}/api/v1/reports/sf7?school_year=2026-2027`;
```

- [ ] **Step 7: Add the frontend test script and run checks**

Add to `saas_frontend/package.json` scripts:

```json
"test": "node --test test/tenant.test.ts",
```

Add this compiler option to `saas_frontend/tsconfig.json` so the Node test can import the TypeScript helper explicitly while `noEmit` remains enabled:

```json
"allowImportingTsExtensions": true,
```

Run from `saas_frontend`:

```bash
npm test
npx tsc --noEmit
NEXT_PUBLIC_API_URL=http://127.0.0.1:8000 NEXT_PUBLIC_ALLOW_REGISTRATION=true npm run build
```

Expected: tests PASS, TypeScript reports no errors, and Next.js exports `out/`.

---

### Task 7: Run curriculum verification before persisting solver output

**Files:**
- Modify: `saas_backend/app/services/build_jobs.py:28-35,273-280,341-359`
- Test: `saas_backend/tests/test_build_compliance.py`

**Interfaces:**
- Consumes: `verify_schedule` from `app.services.curriculum_verifier`.
- Produces: `verify_build_output(...) -> dict`, compliance conflicts and metrics in `BuildArtifact`.

- [ ] **Step 1: Write failing verifier-integration tests**

```python
from app.services.build_jobs import verify_build_output


def test_verify_build_output_accepts_clean_schedule():
    result = verify_build_output(
        schedule=[(1, "English", 0, 2)],
        section_ids=[1],
        lesson_frequency={"English": 1},
        section_subjects={1: ["English"]},
        teachers=[],
        section_teacher={},
    )
    assert result["valid"] is True
    assert result["violation_count"] == 0


def test_verify_build_output_detects_flag_ceremony_violation():
    result = verify_build_output(
        schedule=[(1, "English", 0, 1)],
        section_ids=[1],
        lesson_frequency={"English": 1},
        section_subjects={1: ["English"]},
        teachers=[],
        section_teacher={},
    )
    assert result["valid"] is False
    assert any("RA8491" in violation for violation in result["violations"])
```

- [ ] **Step 2: Run the tests and verify failure**

Run: `python -m pytest saas_backend/tests/test_build_compliance.py -q`
Expected: FAIL because `verify_build_output` does not exist.

- [ ] **Step 3: Implement the verifier adapter**

Add to `build_jobs.py` imports:

```python
from app.services.curriculum_verifier import verify_schedule
```

Add before `BuildJobService`:

```python
def verify_build_output(
    schedule: list[tuple[int, str, int, int]],
    section_ids: list[int],
    lesson_frequency: dict[str, int],
    section_subjects: dict[int, list[str]],
    teachers: list[TeacherSpec],
    section_teacher: dict[tuple[int, str], str],
) -> dict:
    section_requirements = {
        section_id: {title: lesson_frequency[title] for title in section_subjects[section_id]}
        for section_id in section_ids
    }
    return verify_schedule(
        schedule=schedule,
        sections=section_ids,
        teacher_assignments={teacher.name: teacher.specializations for teacher in teachers},
        section_teacher=section_teacher,
        section_requirements=section_requirements,
        teacher_max_weekly={teacher.name: teacher.max_weekly_periods for teacher in teachers},
    )
```

- [ ] **Step 4: Invoke verification before entry persistence**

After `loads = compute_teacher_loads(...)` and before creating the artifact, add:

```python
compliance = verify_build_output(
    schedule=result.schedule,
    section_ids=[section.id for section in sections],
    lesson_frequency=lesson_frequency,
    section_subjects=section_subjects,
    teachers=teachers,
    section_teacher=section_teacher,
)
```

Append compliance conflicts:

```python
for message in compliance["violations"]:
    conflicts.append(
        BuildConflict(
            code="DEPED_COMPLIANCE",
            message=message,
            suggested_action="Review the generated schedule against DepEd requirements before finalizing.",
        )
    )
```

Add to artifact metrics:

```python
"deped_compliance": compliance,
```

Keep `_persist_entries(...)` after this verification call. Pending entries remain drafts; the artifact exposes whether they are compliant before finalization.

- [ ] **Step 5: Run compliance and scheduler tests**

Run: `python -m pytest saas_backend/tests/test_build_compliance.py saas_backend/tests/test_scheduler_benchmark.py -q`
Expected: PASS.

---

### Task 8: Run the complete local verification gate

**Files:**
- No new files. Review all changes from Tasks 1-7.

**Interfaces:**
- Consumes: all local code changes.
- Produces: verified backend, frontend export, and production Docker build.

- [ ] **Step 1: Review the working tree without staging**

Run:

```bash
git status --short
git diff --check
```

Expected: no whitespace errors; only files touched by this plan plus pre-existing user changes are present.

- [ ] **Step 2: Run the backend suite**

Run: `python -m pytest saas_backend/tests -q`
Expected: all tests pass.

- [ ] **Step 3: Run frontend tests, type checking, and production export**

Run from `saas_frontend`:

```bash
npm test
npx tsc --noEmit
NEXT_PUBLIC_API_URL=http://127.0.0.1:8000 NEXT_PUBLIC_ALLOW_REGISTRATION=false npm run build
```

Expected: all commands succeed and `saas_frontend/out` is regenerated.

- [ ] **Step 4: Build the production Docker image**

Run from `saas_backend`:

```bash
docker build -t scas-api:local .
```

Expected: build succeeds. If Docker is unavailable, record the blocker and do not claim image verification.

- [ ] **Step 5: Smoke-test production startup locally with SQLite**

Run from `saas_backend`:

```bash
ENVIRONMENT=production DATABASE_URL=sqlite:///./production-smoke.db SECRET_KEY=local-smoke-secret-with-at-least-32-characters ALLOW_REGISTRATION=false CORS_ORIGINS=https://aquinianschedule.pages.dev python scripts/start_production.py
```

Expected: Alembic reaches `head`, Uvicorn starts on port 8000, and `/health` returns `200`. Stop the process after the check. Remove only the smoke database created by this command.

---

### Task 9: Provision Neon and Render, then deploy the API

**Files:**
- No source changes. Render configuration uses root directory `saas_backend` and `saas_backend/Dockerfile`.

**Interfaces:**
- Consumes: verified production image, user access to Neon and Render, approved Git source.
- Produces: live Render API origin, Neon `DATABASE_URL`, Render `SECRET_KEY`, healthy migrated API.

- [ ] **Step 1: Confirm deployment authorization and source**

Deployment from a Git remote requires the user to explicitly approve the exact files/commit and push. Run `git status --short` and `git diff --stat`; do not stage or push pre-existing user changes without approval. If no approved remote source exists, stop before creating the Render service and report the blocker.

- [ ] **Step 2: Create or select the Neon free project**

In the user's Neon account, create a free PostgreSQL project in a region near the Render service. Copy the pooled connection string. It must use `postgresql://` or `postgresql+psycopg2://` and include `sslmode=require`. Store it as `DATABASE_URL`; never print it in logs or commit it.

- [ ] **Step 3: Generate secrets without displaying them**

Run in the deployment shell:

```bash
export SECRET_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"
export ADMIN_PASSWORD="$(python -c 'import secrets; print(secrets.token_urlsafe(24))')"
unset HISTFILE
```

Do not echo either variable. `ADMIN_PASSWORD` is used only for the one-time bootstrap; `SECRET_KEY` is stored in Render.

- [ ] **Step 4: Create the Render Docker web service**

Create a free Docker web service from the approved repository/branch. Configure:

- Root directory: `saas_backend`
- Dockerfile path: `Dockerfile`
- Instance type: free
- Health check path: `/health`
- `ENVIRONMENT=production`
- `DATABASE_URL` = Neon connection string
- `SECRET_KEY` = generated value
- `ALLOW_REGISTRATION=false`
- `CORS_ORIGINS=https://aquinianschedule.pages.dev`
- `ACCESS_TOKEN_EXPIRE_MINUTES=480`

Do not configure `GEMINI_API_KEY` unless the user explicitly provides one; the deterministic fallback remains available.

- [ ] **Step 5: Deploy and capture the Render origin**

Deploy the service. Read the exact service URL shown by Render into the shell without guessing it:

```bash
read -r -p "Render service URL: " RENDER_API_URL
export RENDER_API_URL="${RENDER_API_URL%/}"
```

Do not add a trailing slash when using it in later frontend builds.

- [ ] **Step 6: Verify startup and health**

Run:

```bash
curl --fail --silent --show-error "$RENDER_API_URL/health"
```

Expected: JSON containing `"status":"ok"`. Check Render logs for successful Alembic migration output and no secret values.

---

### Task 10: Bootstrap the demo administrator and verify the live API

**Files:**
- No source changes. Runs `saas_backend/scripts/bootstrap_production.py` against Neon.

**Interfaces:**
- Consumes: Neon `DATABASE_URL`, generated `ADMIN_PASSWORD`, Render API origin.
- Produces: one `default-tenant` administrator, BSANHS Grade 10 demo data, verified auth/CORS/tenant behavior.

- [ ] **Step 1: Export the Neon connection string in the local shell**

Set `DATABASE_URL` to the same Neon value stored in Render, then set:

```bash
export BOOTSTRAP_ADMIN_USERNAME="admin@deped.gov.ph"
export BOOTSTRAP_ADMIN_PASSWORD="$ADMIN_PASSWORD"
export BOOTSTRAP_TENANT_ID="default-tenant"
```

If `ADMIN_PASSWORD` is no longer available, generate a new one with the same `secrets.token_urlsafe(24)` command before bootstrapping. Do not print it.

- [ ] **Step 2: Run the one-time bootstrap**

Run from `saas_backend`:

```bash
python scripts/bootstrap_production.py
```

Expected: one JSON line containing the username, tenant, Grade 10, and non-zero counts for sections, faculty, rooms, subjects, and schedule entries. It must not contain the password.

- [ ] **Step 3: Verify CORS preflight**

Run:

```bash
curl --silent --show-error -o /dev/null -w '%{http_code}\n' -X OPTIONS "$RENDER_API_URL/api/v1/auth/token" -H 'Origin: https://aquinianschedule.pages.dev' -H 'Access-Control-Request-Method: POST' -H 'Access-Control-Request-Headers: content-type'
```

Expected: `200` and an `Access-Control-Allow-Origin` value matching the Pages origin.

- [ ] **Step 4: Verify anonymous and wrong-tenant rejection**

Run:

```bash
curl --silent --show-error -o /dev/null -w '%{http_code}\n' "$RENDER_API_URL/api/v1/faculty"
```

Expected: `401`.

- [ ] **Step 5: Log in without printing the token or password**

Run:

```bash
export TOKEN="$(python - <<'PY'
import json
import os
import urllib.parse
import urllib.request

body = urllib.parse.urlencode({
    "username": "admin@deped.gov.ph",
    "password": os.environ["BOOTSTRAP_ADMIN_PASSWORD"],
}).encode()
request = urllib.request.Request(
    os.environ["RENDER_API_URL"] + "/api/v1/auth/token",
    data=body,
    headers={"Content-Type": "application/x-www-form-urlencoded"},
)
with urllib.request.urlopen(request) as response:
    payload = json.load(response)
assert payload["role"] == "admin"
assert payload["tenant_id"] == "default-tenant"
print(payload["access_token"])
PY
)"
```

Expected: command succeeds and `TOKEN` is set; no credential is displayed.

- [ ] **Step 6: Verify authenticated reads and strict tenant mismatch**

Run:

```bash
curl --fail --silent --show-error "$RENDER_API_URL/api/v1/faculty" -H "Authorization: Bearer $TOKEN" >/dev/null
curl --silent --show-error -o /dev/null -w '%{http_code}\n' "$RENDER_API_URL/api/v1/faculty?tenant_id=foreign-tenant" -H "Authorization: Bearer $TOKEN"
```

Expected: first request succeeds; second returns `403`.

- [ ] **Step 7: Verify demo counts through the API**

Run:

```bash
python - <<'PY'
import json
import os
import urllib.request

for path in ("faculty", "rooms", "subjects", "schedule-entries"):
    request = urllib.request.Request(
        os.environ["RENDER_API_URL"] + "/api/v1/" + path,
        headers={"Authorization": "Bearer " + os.environ["TOKEN"]},
    )
    with urllib.request.urlopen(request) as response:
        rows = json.load(response)
    assert rows, path + " returned no demo data"
    print(path, len(rows))
PY
```

Expected: non-zero counts for all four resources.

---

### Task 11: Redeploy Cloudflare Pages and run live browser verification

**Files:**
- Rebuild `saas_frontend/out`; no source changes unless verification finds a defect.

**Interfaces:**
- Consumes: `RENDER_API_URL`, verified frontend build, generated admin credentials.
- Produces: live integrated site, verified golden paths, one-time credential handoff.

- [ ] **Step 1: Build the frontend with the live API origin**

From the repository root:

```bash
cd saas_frontend
NEXT_PUBLIC_API_URL="${RENDER_API_URL%/}" NEXT_PUBLIC_ALLOW_REGISTRATION=false npm run build
cd ..
```

Expected: production export succeeds.

- [ ] **Step 2: Deploy to the existing Cloudflare Pages project**

Run:

```bash
npx wrangler pages deploy saas_frontend/out --project-name aquinianschedule
```

Expected: Wrangler reports a successful production deployment for `aquinianschedule`.

- [ ] **Step 3: Verify static routes**

Run:

```bash
for path in login build conflicts evaluate manage/faculty manage/rooms manage/subjects; do
  code="$(curl --silent --show-error -o /dev/null -w '%{http_code}' "https://aquinianschedule.pages.dev/$path/")"
  printf '%s %s\n' "$code" "$path"
done
```

Expected: every route returns `200`.

- [ ] **Step 4: Invoke the in-app browser skill and test login**

Use `in-app-browser:skills` to open `https://aquinianschedule.pages.dev/login/`. Verify:

- The page loads without a console CORS error.
- No Create Account tab is visible.
- Login with `admin@deped.gov.ph` and the generated password succeeds.
- The dashboard shows non-zero demo counts.
- Logout clears both `ascs_token` and `ascs_user`.

- [ ] **Step 5: Test management and tenant consistency**

In the browser:

- Open Faculty, Rooms, and Subjects.
- Create one clearly named test record in each manager and verify it appears.
- Delete only those three test records after verification.
- Confirm no request payload contains `local-tenant`.

- [ ] **Step 6: Test build generation and curriculum verification**

In the browser:

- Open Build.
- Generate a small Grade 10 schedule using the seeded data.
- Poll until the job succeeds or fails with a visible message.
- Invoke the `curriculum-and-schedule-verifier` skill on the solver output before treating it as valid.
- Confirm the artifact includes `deped_compliance` metrics/conflicts.
- Do not finalize a schedule with unresolved DepEd compliance violations during acceptance testing.

- [ ] **Step 7: Test conflicts, evaluation, and report export**

In the browser:

- Open Conflicts and confirm the page loads authenticated data.
- Run one short evaluation with one trial and a small time limit; confirm it reaches a terminal state.
- Download the SF-7 report from the dashboard and confirm an `.xlsx` file is produced.
- Confirm report requests use `/api/v1/reports/sf7` and no cross-tenant query is sent.

- [ ] **Step 8: Verify cold-start behavior**

Allow the Render free service to sleep or use its dashboard sleep control if available. Load the login page and make one authenticated request. Confirm the frontend remains in a loading state until the API wakes, then either succeeds or shows a controlled error rather than a blank page.

- [ ] **Step 9: Clear local credential artifacts and hand off once**

Unset shell credentials after verification:

```bash
unset TOKEN ADMIN_PASSWORD BOOTSTRAP_ADMIN_PASSWORD DATABASE_URL SECRET_KEY
```

Provide the user with:

- Site: `https://aquinianschedule.pages.dev`
- Username: `admin@deped.gov.ph`
- Password: the generated password, shown once
- Warning: the free API may take about a minute to wake after inactivity, and active jobs may need to be resubmitted after a restart.

Do not include the password in a file, commit, screenshot, or persistent memory.

---

## Spec Coverage Map

- Spec sections 1-3: Tasks 9-11 implement the Pages → Render → Neon topology.
- Spec section 4: Tasks 4, 6, and 9 define component responsibilities.
- Spec section 5: Tasks 1, 4, 6, and 9 implement production/frontend configuration.
- Spec section 6: Tasks 2, 3, and 6 implement authentication, registration, tenant, and report security.
- Spec section 7: Tasks 4 and 5 implement migrations and one-time bootstrap.
- Spec section 8: Task 4 implements the slim production image.
- Spec section 9: Tasks 2, 3, 6, and 11 implement and verify request/error behavior.
- Spec section 10: Tasks 9-11 implement the deployment sequence.
- Spec section 11: Tasks 1-8 and 10-11 implement automated and live acceptance checks.
- Spec section 12: Tasks 5 and 9-11 preserve rollback and non-destructive recovery constraints.
- Spec section 13: Global constraints and the absence of additional infrastructure tasks keep excluded scope out.
