"""
saas_backend/app/services/evaluation_jobs.py

Background runner for the 10-trial research evaluation.

Ten full solves take minutes, so the HTTP request only creates the run; the
client polls `GET /evaluation/{run_id}` (same pattern as build jobs).
"""
from __future__ import annotations

from concurrent.futures import Future, ThreadPoolExecutor
from datetime import datetime, timezone
from threading import Lock
from uuid import uuid4

from app.db.database import SessionLocal
from app.models.entities import EvaluationRun
from app.services.evaluation import EvalConfig, build_dataset_from_db, report_to_csv, run_trials


class EvaluationService:
    def __init__(self) -> None:
        self._executor = ThreadPoolExecutor(max_workers=2)
        self._futures: dict[str, Future] = {}
        self._lock = Lock()

    def create_run(self, tenant_id: str, config: EvalConfig) -> str:
        run_id = str(uuid4())
        now = datetime.now(timezone.utc)
        with SessionLocal() as db:
            db.add(
                EvaluationRun(
                    id=run_id,
                    tenant_id=tenant_id,
                    status="queued",
                    config={
                        "grade_levels": config.grade_levels,
                        "programs": config.programs,
                        "trials": config.trials,
                        "days_per_week": config.days_per_week,
                        "periods_per_day": config.periods_per_day,
                        "max_time_in_seconds": config.max_time_in_seconds,
                        "seed_start": config.seed_start,
                        "accuracy_target": config.accuracy_target,
                        "time_target_seconds": config.time_target_seconds,
                        "sections_per_grade": config.sections_per_grade,
                    },
                    created_at=now,
                    updated_at=now,
                )
            )
            db.commit()

        with self._lock:
            self._futures[run_id] = self._executor.submit(self._run, run_id, tenant_id, config)
        return run_id

    def get_run(self, run_id: str) -> dict | None:
        with SessionLocal() as db:
            row = db.query(EvaluationRun).filter(EvaluationRun.id == run_id).first()
            if not row:
                return None
            return {
                "run_id": row.id,
                "tenant_id": row.tenant_id,
                "status": row.status,
                "config": row.config,
                "report": row.report,
                "error": row.error,
                "created_at": row.created_at.isoformat() if row.created_at else None,
                "updated_at": row.updated_at.isoformat() if row.updated_at else None,
            }

    def get_run_tenant(self, run_id: str) -> str | None:
        with SessionLocal() as db:
            row = db.query(EvaluationRun).filter(EvaluationRun.id == run_id).first()
            return row.tenant_id if row else None

    def get_csv(self, run_id: str) -> str | None:
        run = self.get_run(run_id)
        if not run or not run.get("report"):
            return None
        return report_to_csv(run["report"])

    def _run(self, run_id: str, tenant_id: str, config: EvalConfig) -> None:
        self._update(run_id, status="running")
        try:
            with SessionLocal() as db:
                dataset = build_dataset_from_db(db, tenant_id, config)
            report = run_trials(dataset, config)
            self._update(run_id, status="succeeded", report=report, error=None)
        except Exception as exc:  # noqa: BLE001
            self._update(run_id, status="failed", error=str(exc))

    def _update(self, run_id: str, **kwargs) -> None:
        with SessionLocal() as db:
            row = db.query(EvaluationRun).filter(EvaluationRun.id == run_id).first()
            if not row:
                return
            for key, value in kwargs.items():
                setattr(row, key, value)
            row.updated_at = datetime.now(timezone.utc)
            db.commit()


evaluation_service = EvaluationService()
