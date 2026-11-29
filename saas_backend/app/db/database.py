"""
saas_backend/app/db/database.py
SQLAlchemy engine + session + declarative Base.

Uses SQLite by default (file: saas_backend/scas.db).
Override with DATABASE_URL env var for PostgreSQL in production.
"""

import os
from pathlib import Path
from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

def _default_sqlite_url() -> str:
    data_dir = os.getenv("SCAS_DATA_DIR")
    if data_dir:
        Path(data_dir).mkdir(parents=True, exist_ok=True)
        return f"sqlite:///{Path(data_dir) / 'scas.db'}"
    return "sqlite:///./scas.db"

def normalize_database_url(url: str) -> str:
    if url.startswith("postgres://"):
        return "postgresql+psycopg2://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        return "postgresql+psycopg2://" + url[len("postgresql://"):]
    return url


DATABASE_URL: str = normalize_database_url(
    os.getenv("DATABASE_URL") or os.getenv("SCAS_DATABASE_URL") or _default_sqlite_url()
)

# connect_args is only needed for SQLite (check_same_thread=False)
connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}

engine = create_engine(
    DATABASE_URL,
    connect_args=connect_args,
    echo=False,  # set True for SQL query logging during dev
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


# ── FastAPI dependency ───────────────────────────────────────────────────────
def get_db():
    """Yield a DB session and ensure it is closed after the request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
