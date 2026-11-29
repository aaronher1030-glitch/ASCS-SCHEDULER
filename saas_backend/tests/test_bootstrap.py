import os
from pathlib import Path
import subprocess
import sys

import pytest

from app.core.security import verify_password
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
    assert verify_password("generated-password", user.hashed_password)
    assert result["schedule_entries_count"] == 1113
    assert "generated-password" not in str(result)


def test_bootstrap_refuses_existing_admin(db_session):
    db_session.add(User(
        username="admin@deped.gov.ph",
        hashed_password="existing",
        role="admin",
        tenant_id="default-tenant",
    ))
    db_session.commit()
    with pytest.raises(bootstrap.BootstrapError, match="already exists"):
        bootstrap.bootstrap_demo(db_session, "admin@deped.gov.ph", "new", "default-tenant")


def test_bootstrap_refuses_populated_tenant(db_session):
    db_session.add(Faculty(
        name="Existing",
        department="General",
        employment_type="Full-time",
        tenant_id="default-tenant",
    ))
    db_session.commit()
    with pytest.raises(bootstrap.BootstrapError, match="already contains data"):
        bootstrap.bootstrap_demo(db_session, "admin@deped.gov.ph", "new", "default-tenant")


@pytest.mark.parametrize(
    "username,password,tenant_id",
    [("", "password", "default-tenant"), ("admin", "", "default-tenant"), ("admin", "password", "")],
)
def test_bootstrap_requires_all_credentials(db_session, username, password, tenant_id):
    with pytest.raises(bootstrap.BootstrapError, match="required"):
        bootstrap.bootstrap_demo(db_session, username, password, tenant_id)


def test_direct_bootstrap_script_execution_finds_backend_package():
    env = os.environ.copy()
    env.pop("DATABASE_URL", None)
    backend_root = Path(__file__).resolve().parents[1]

    result = subprocess.run(
        [sys.executable, "scripts/bootstrap_production.py"],
        cwd=backend_root,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )

    assert result.returncode != 0
    assert "DATABASE_URL must be a PostgreSQL connection string" in result.stderr
    assert "ModuleNotFoundError" not in result.stderr
