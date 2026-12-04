"""
saas_backend/app/main.py
SCAS FastAPI application — registers all routers.
"""

import os

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

# ── DB bootstrap ──────────────────────────────────────────────────────────────
from app.db.database import Base, engine
from app.models import entities  # noqa: F401 — registers all ORM models with Base

if os.getenv("ENVIRONMENT", "development") != "production":
    Base.metadata.create_all(bind=engine)
    from app.db.schema_sync import sync_schema  # noqa: E402
    sync_schema(engine)

# ── App instance ──────────────────────────────────────────────────────────────
app = FastAPI(
    title="SCAS Scheduler API",
    version="0.2.0",
    description=(
        "Multi-tenant AI-powered Automated Class Scheduling System — "
        "FastAPI + SQLAlchemy + OR-Tools CP-SAT."
    ),
)

# ── CORS ──────────────────────────────────────────────────────────────────────
ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        "CORS_ORIGINS",
        "https://aquinianschedule.pages.dev,http://localhost:6767,http://localhost:3000,http://localhost:8501",
    ).split(",")
    if origin.strip()
]

# Auth uses Bearer tokens in headers (no cookies), so a wildcard origin is safe
# and lets an arbitrarily-deployed frontend reach this API without per-origin config.
if not ALLOWED_ORIGINS or "*" in ALLOWED_ORIGINS:
    ALLOWED_ORIGINS = ["*"]
    _ALLOW_CREDENTIALS = False
else:
    _ALLOW_CREDENTIALS = True

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=_ALLOW_CREDENTIALS,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Routers ───────────────────────────────────────────────────────────────────
from app.api.routes_auth              import router as auth_router
from app.api.routes_build_jobs        import router as build_jobs_router
from app.api.routes_conflicts         import router as conflicts_router
from app.api.routes_conflict_logs     import router as conflict_logs_router
from app.api.routes_faculty           import router as faculty_router
from app.api.routes_imports           import router as imports_router
from app.api.routes_rooms             import router as rooms_router
from app.api.routes_schedule_entries  import router as schedule_entries_router
from app.api.routes_subjects          import router as subjects_router
from app.api.routes_sections          import router as sections_router
from app.api.routes_evaluation        import router as evaluation_router
from app.api.routes_ai                import router as ai_router
from app.api.routes_demo              import router as demo_router

# Original domain routers
app.include_router(auth_router,             prefix="/api/v1", tags=["auth"])
app.include_router(build_jobs_router,       prefix="/api/v1", tags=["build-jobs"])
app.include_router(conflicts_router,        prefix="/api/v1", tags=["conflicts"])
app.include_router(imports_router,          prefix="/api/v1", tags=["imports"])

# Phase-1/2 scheduling domain routers
app.include_router(faculty_router,          prefix="/api/v1", tags=["faculty"])
app.include_router(rooms_router,            prefix="/api/v1", tags=["rooms"])
app.include_router(subjects_router,         prefix="/api/v1", tags=["subjects"])
app.include_router(sections_router,         prefix="/api/v1", tags=["sections"])
app.include_router(schedule_entries_router, prefix="/api/v1", tags=["schedule-entries"])
app.include_router(conflict_logs_router,    prefix="/api/v1", tags=["conflict-logs"])
app.include_router(evaluation_router,       prefix="/api/v1", tags=["evaluation"])

# AI router
app.include_router(ai_router,               prefix="/api/v1", tags=["ai"])

# Demo router
app.include_router(demo_router,             prefix="/api/v1", tags=["demo"])

# Reports router (SF-7 eSF7 export, teacher load)
from app.api.routes_reports import router as reports_router
app.include_router(reports_router)


# ── Health check ──────────────────────────────────────────────────────────────
@app.get("/health", tags=["health"])
def health() -> dict[str, str]:
    return {"status": "ok", "version": "0.2.0"}


# ── Static Frontend (for Aquinian Schedule desktop bundle) ────────────────────
from pathlib import Path
from fastapi.staticfiles import StaticFiles

_static_env = os.getenv("SCAS_STATIC_DIR")
_default_out = Path(__file__).resolve().parents[2] / "saas_frontend" / "out"
_static_dir = Path(_static_env) if _static_env else _default_out
if _static_dir.is_dir():
    app.mount("/", StaticFiles(directory=str(_static_dir), html=True), name="frontend")
