"""
saas_backend/tests/conftest.py
Shared pytest fixtures: in-memory SQLite test database.
"""

import os
import sys

# Ensure `app` package is importable when running pytest from root or saas_backend/
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.security import hash_password
from app.db.database import Base, get_db
from app.main import app
from app.models.entities import User

# ── In-memory SQLite for testing ──────────────────────────────────────────────
TEST_DATABASE_URL = "sqlite:///./test_scas.db"

test_engine = create_engine(
    TEST_DATABASE_URL,
    connect_args={"check_same_thread": False},
)
TestSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)


@pytest.fixture(scope="session", autouse=True)
def create_test_tables():
    """Create all tables once per test session."""
    Base.metadata.create_all(bind=test_engine)
    yield
    Base.metadata.drop_all(bind=test_engine)


@pytest.fixture(autouse=True)
def strict_auth_by_default(monkeypatch):
    """Run the suite with real password checks; demo mode is tested explicitly."""
    monkeypatch.setenv("DEMO_AUTH", "false")


@pytest.fixture()
def db_session():
    """Provide a transactional test DB session that rolls back after each test."""
    connection = test_engine.connect()
    transaction = connection.begin()
    session = TestSessionLocal(bind=connection)
    yield session
    session.close()
    transaction.rollback()
    connection.close()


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


@pytest.fixture()
def client(db_session):
    """FastAPI test client with overridden DB dependency."""
    def override_get_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
