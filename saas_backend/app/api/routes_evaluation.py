from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from app.core.auth import require_roles, require_tenant_access
from app.models.entities import User
from app.services.curriculum import GRADE_LEVELS, PROGRAMS
from app.services.evaluation import EvalConfig
from app.services.evaluation_jobs import evaluation_service

router = APIRouter(prefix="/evaluation", tags=["evaluation"])


class EvaluationRunRequest(BaseModel):
    tenant_id: str = "default-tenant"
    grade_levels: list[str] = Field(default_factory=lambda: list(GRADE_LEVELS))
    programs: list[str] | None = None
    trials: int = Field(default=10, ge=1, le=30)
    days_per_week: int = Field(default=5, ge=3, le=6)
    periods_per_day: int = Field(default=10, ge=1, le=12)
    max_time_in_seconds: int = Field(default=60, ge=5, le=300)
    seed_start: int = Field(default=1, ge=1, le=10_000)
    accuracy_target: float = Field(default=95.0, ge=0, le=100)
    time_target_seconds: float = Field(default=60.0, ge=1, le=600)


class EvaluationRunResponse(BaseModel):
    run_id: str
    tenant_id: str
    status: str
    config: dict[str, Any]
    report: dict[str, Any] | None = None
    error: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


def _assert_tenant(run_id: str, tenant_id: str) -> None:
    run_tenant = evaluation_service.get_run_tenant(run_id)
    if run_tenant is None:
        raise HTTPException(status_code=404, detail="Evaluation run not found.")
    if run_tenant != tenant_id:
        raise HTTPException(status_code=403, detail="Evaluation run tenant mismatch.")


@router.post("/run", response_model=EvaluationRunResponse, status_code=202)
def create_evaluation_run(
    payload: EvaluationRunRequest,
    _: User = Depends(require_roles("admin", "scheduler")),
    tenant_id: str = Depends(require_tenant_access),
) -> EvaluationRunResponse:
    if payload.tenant_id != tenant_id:
        raise HTTPException(status_code=403, detail="Payload tenant_id does not match authenticated tenant.")

    invalid_grades = [g for g in payload.grade_levels if g not in GRADE_LEVELS]
    if invalid_grades:
        raise HTTPException(
            status_code=422,
            detail=f"Invalid grade levels {invalid_grades}. Expected a subset of {GRADE_LEVELS}.",
        )
    if payload.programs:
        invalid_programs = [p for p in payload.programs if p not in PROGRAMS]
        if invalid_programs:
            raise HTTPException(
                status_code=422,
                detail=f"Invalid programs {invalid_programs}. Expected a subset of {PROGRAMS}.",
            )

    config = EvalConfig(
        grade_levels=payload.grade_levels,
        programs=payload.programs,
        trials=payload.trials,
        days_per_week=payload.days_per_week,
        periods_per_day=payload.periods_per_day,
        max_time_in_seconds=payload.max_time_in_seconds,
        seed_start=payload.seed_start,
        accuracy_target=payload.accuracy_target,
        time_target_seconds=payload.time_target_seconds,
    )
    run_id = evaluation_service.create_run(tenant_id, config)
    run = evaluation_service.get_run(run_id)
    return EvaluationRunResponse(**run)


@router.get("/{run_id}", response_model=EvaluationRunResponse)
def get_evaluation_run(
    run_id: str,
    _: User = Depends(require_roles("admin", "scheduler", "registrar", "viewer")),
    tenant_id: str = Depends(require_tenant_access),
) -> EvaluationRunResponse:
    _assert_tenant(run_id, tenant_id)
    run = evaluation_service.get_run(run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Evaluation run not found.")
    return EvaluationRunResponse(**run)


@router.get("/{run_id}/csv", response_class=PlainTextResponse)
def download_evaluation_csv(
    run_id: str,
    _: User = Depends(require_roles("admin", "scheduler", "registrar", "viewer")),
    tenant_id: str = Depends(require_tenant_access),
) -> PlainTextResponse:
    _assert_tenant(run_id, tenant_id)
    csv_text = evaluation_service.get_csv(run_id)
    if csv_text is None:
        raise HTTPException(status_code=404, detail="Evaluation report is not ready.")
    return PlainTextResponse(
        content=csv_text,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="evaluation_{run_id}.csv"'},
    )
