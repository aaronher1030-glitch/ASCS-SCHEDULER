import os
from pathlib import Path
import subprocess
import sys

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect
from sqlalchemy.engine import make_url

from scripts import start_production


def test_startup_validates_migrates_then_execs(monkeypatch):
    events = []
    monkeypatch.setenv("PORT", "10000")
    monkeypatch.setattr(start_production.os, "name", "posix")
    monkeypatch.setattr(
        start_production,
        "validate_production_config",
        lambda: events.append("validate"),
    )
    monkeypatch.setattr(
        start_production.command,
        "upgrade",
        lambda config, revision: events.append("migrate"),
    )
    monkeypatch.setattr(
        start_production.os,
        "execvp",
        lambda file, args: events.append(("exec", file, args)),
    )

    start_production.main()

    assert events[0] == "validate"
    assert events[1] == "migrate"
    assert events[2][0] == "exec"
    assert events[2][1] == sys.executable
    assert events[2][2][:3] == [sys.executable, "-m", "uvicorn"]
    assert "app.main:app" in events[2][2]
    assert events[2][2][-2:] == ["--port", "10000"]


def test_startup_uses_subprocess_on_windows(monkeypatch):
    events = []
    monkeypatch.setattr(start_production.os, "name", "nt")
    monkeypatch.setattr(start_production, "validate_production_config", lambda: None)
    monkeypatch.setattr(start_production.command, "upgrade", lambda config, revision: None)
    monkeypatch.setattr(
        start_production.subprocess,
        "call",
        lambda args: events.append(args) or 0,
    )

    start_production.main()

    assert events[0][:3] == [sys.executable, "-m", "uvicorn"]
    assert "app.main:app" in events[0]


def test_direct_script_execution_finds_backend_package():
    env = os.environ.copy()
    env["ENVIRONMENT"] = "production"
    env.pop("DATABASE_URL", None)
    env.pop("SECRET_KEY", None)
    env["ALLOW_REGISTRATION"] = "false"
    env["CORS_ORIGINS"] = ""
    backend_root = Path(__file__).resolve().parents[1]

    result = subprocess.run(
        [sys.executable, "scripts/start_production.py"],
        cwd=backend_root,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )

    assert result.returncode != 0
    assert "DATABASE_URL is required in production" in result.stderr
    assert "ModuleNotFoundError" not in result.stderr


def test_migration_chain_has_one_complete_head():
    config = Config("alembic.ini")
    scripts = ScriptDirectory.from_config(config)

    assert scripts.get_heads() == ["0004"]
    revisions = list(scripts.walk_revisions())
    assert {revision.revision for revision in revisions} == {
        "0001_initial_schema",
        "0002_scheduling_domain",
        "0003",
        "0004",
    }


def test_fresh_database_migrations_create_runtime_schema(tmp_path, monkeypatch):
    database_url = f"sqlite:///{(tmp_path / 'migrations.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", database_url)
    config = Config("alembic.ini")

    command.upgrade(config, "head")

    from app.db.database import Base

    engine = create_engine(database_url)
    inspector = inspect(engine)
    assert set(inspector.get_table_names()) - {"alembic_version"} == set(Base.metadata.tables)
    for table_name, table in Base.metadata.tables.items():
        migrated_columns = {
            column["name"] for column in inspector.get_columns(table_name)
        }
        assert migrated_columns == set(table.columns.keys()), table_name


def test_plain_postgres_urls_select_the_installed_psycopg2_driver():
    from app.db.database import normalize_database_url

    for scheme in ("postgres://", "postgresql://"):
        normalized = normalize_database_url(
            f"{scheme}user:password@db.example/school?sslmode=require"
        )
        assert make_url(normalized).drivername == "postgresql+psycopg2"


def test_explicit_database_drivers_and_sqlite_urls_are_preserved():
    from app.db.database import normalize_database_url

    explicit = "postgresql+psycopg://user:password@db.example/school"
    sqlite = "sqlite:///./scas.db"

    assert normalize_database_url(explicit) == explicit
    assert normalize_database_url(sqlite) == sqlite


def test_requirements_include_the_pdf_parser_dependency():
    backend_root = Path(__file__).resolve().parents[1]

    for filename in ("requirements.txt", "requirements-prod.txt"):
        requirements = (backend_root / filename).read_text(encoding="utf-8").splitlines()
        packages = {
            line.strip().split("[", 1)[0].split("=", 1)[0].lower()
            for line in requirements
            if line.strip() and not line.lstrip().startswith("#")
        }
        assert "pypdf" in packages, filename
