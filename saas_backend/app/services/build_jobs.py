from __future__ import annotations

from concurrent.futures import Future, ThreadPoolExecutor
from datetime import datetime, timezone
from threading import Event, Lock, Thread
import time


def _current_rss_mb() -> float:
    """Best-effort current process RSS in megabytes (cross-platform)."""
    # Linux /proc (available on Render)
    try:
        with open("/proc/self/statm") as f:
            rss_pages = int(f.read().split()[1])
        return rss_pages * 4096 / (1024 * 1024)
    except Exception:
        pass
    # macOS / BSD resource (ru_maxrss is bytes)
    try:
        import resource

        rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        if rss > 10 ** 7:
            return rss / (1024 * 1024)
        return rss / 1024.0
    except Exception:
        pass
    # Optional psutil fallback (not required)
    try:
        import psutil

        return psutil.Process().memory_info().rss / (1024 * 1024)
    except Exception:
        return 0.0
from uuid import uuid4

from app.db.database import SessionLocal
from app.models.entities import (
    BuildJob,
    ConflictLog,
    Faculty,
    Room,
    ScheduleEntry,
    ScheduleVersion,
    Section,
    Subject,
)
from app.schemas.build_jobs import (
    BuildArtifact,
    BuildConflict,
    BuildJobCreateRequest,
    BuildJobResponse,
    BuildStatus,
    ScheduledClass,
)
from app.services.ai_interpreter import interpret_schedule_request
from app.services.curriculum_verifier import verify_schedule
from app.services.scheduler_core import (
    assign_rooms,
    build_and_solve,
    compute_teacher_loads,
    verify_availability,
    verify_room_conflicts,
)
from app.services.teacher_allocator import (
    SectionSpec,
    SubjectSpec,
    TeacherSpec,
    allocate_teachers,
    summarize_allocation,
)


def verify_build_output(
    schedule: list[tuple[int, str, int, int]],
    section_ids: list[int],
    lesson_frequency: dict[str, int],
    section_subjects: dict[int, list[str]],
    teachers: list[TeacherSpec],
    section_teacher: dict[tuple[int, str], str],
) -> dict:
    section_requirements = {
        section_id: {
            title: lesson_frequency[title]
            for title in section_subjects[section_id]
        }
        for section_id in section_ids
    }
    return verify_schedule(
        schedule=schedule,
        sections=section_ids,
        teacher_assignments={
            teacher.name: teacher.specializations
            for teacher in teachers
        },
        section_teacher=section_teacher,
        section_requirements=section_requirements,
        teacher_max_weekly={
            teacher.name: teacher.max_weekly_periods
            for teacher in teachers
        },
    )


class BuildJobService:
    def __init__(self) -> None:
        self._executor = ThreadPoolExecutor(max_workers=1)
        self._futures: dict[str, Future] = {}
        self._lock = Lock()

    # ──────────────────────────────────────────────────────────
    #  PUBLIC API
    # ──────────────────────────────────────────────────────────

    def create_job(self, payload: BuildJobCreateRequest) -> BuildJobResponse:
        now = datetime.now(timezone.utc)
        job_id = str(uuid4())
        db_job = BuildJob(
            id=job_id,
            tenant_id=payload.tenant_id,
            school_id=payload.school_id,
            status=BuildStatus.queued.value,
            request_payload=payload.model_dump(),
            created_at=now,
            updated_at=now,
            error=None,
            artifact=None,
            progress=5,
        )
        with SessionLocal() as db:
            db.add(db_job)
            db.commit()

        with self._lock:
            self._futures[job_id] = self._executor.submit(self._run_job, job_id, payload)
        return self.get_job(job_id)

    def get_job(self, job_id: str) -> BuildJobResponse | None:
        with SessionLocal() as db:
            db_job = db.query(BuildJob).filter(BuildJob.id == job_id).first()
            if not db_job:
                return None
            return self._to_schema(db_job)

    def get_job_tenant(self, job_id: str) -> str | None:
        with SessionLocal() as db:
            db_job = db.query(BuildJob).filter(BuildJob.id == job_id).first()
            return db_job.tenant_id if db_job else None

    def list_conflicts(self, job_id: str) -> list[BuildConflict]:
        job = self.get_job(job_id)
        if not job or not job.artifact:
            return []
        return job.artifact.conflicts

    def publish(self, job_id: str) -> BuildJobResponse:
        job = self.get_job(job_id)
        if not job:
            raise KeyError("Build job not found.")
        if job.status not in (BuildStatus.succeeded, BuildStatus.published):
            raise ValueError("Only succeeded jobs can be published.")
        with SessionLocal() as db:
            db_job = db.query(BuildJob).filter(BuildJob.id == job_id).first()
            db_job.status = BuildStatus.published.value
            db_job.progress = 100
            db_job.updated_at = datetime.now(timezone.utc)
            existing_versions = (
                db.query(ScheduleVersion).filter(ScheduleVersion.job_id == job_id).count()
            )
            db.add(
                ScheduleVersion(
                    job_id=job_id,
                    tenant_id=db_job.tenant_id,
                    school_id=db_job.school_id,
                    version_no=existing_versions + 1,
                    status="published",
                    snapshot=db_job.artifact or {},
                )
            )
            db.commit()
            db.refresh(db_job)
            return self._to_schema(db_job)

    def wait_for_update(
        self, job_id: str, since_status: str | None, timeout_seconds: int = 20
    ) -> BuildJobResponse | None:
        deadline = time.time() + max(1, timeout_seconds)
        while time.time() < deadline:
            job = self.get_job(job_id)
            if not job:
                return None
            if since_status is None or job.status.value != since_status:
                return job
            time.sleep(0.75)
        return self.get_job(job_id)

    def resolve_conflict(self, job_id: str, conflict_index: int) -> "BuildJobResponse":
        """
        DEPRECATED: conflict resolution goes through the ConflictLog table.
        See routes_conflict_logs.py and routes_conflicts.py.
        """
        raise ValueError(
            "Conflict resolution has been migrated to the ConflictLog system. "
            "Use POST /api/v1/conflict-logs/{log_id}/resolve instead."
        )

    # ──────────────────────────────────────────────────────────
    #  BACKGROUND WORKER
    # ──────────────────────────────────────────────────────────

    def _run_job(self, job_id: str, payload: BuildJobCreateRequest) -> None:
        self._update_job(job_id, status=BuildStatus.running.value, progress=10)
        peak_rss = {"value": _current_rss_mb()}
        stop_event = Event()

        def _sampler() -> None:
            while not stop_event.is_set():
                peak_rss["value"] = max(peak_rss["value"], _current_rss_mb())
                stop_event.wait(0.5)

        sampler_thread = Thread(target=_sampler, daemon=True)
        sampler_thread.start()
        try:
            sections = [
                SectionSpec(
                    id=section.id,
                    name=section.name,
                    grade_level=section.grade_level,
                    program=section.program,
                    specialization=section.specialization,
                    home_room_id=section.home_room_id,
                )
                for section in payload.sections
            ]
            subjects = [
                SubjectSpec(
                    title=subject.name,
                    freq=subject.freq,
                    subject_type=subject.subject_type,
                    program=subject.program,
                )
                for subject in payload.subjects
            ]
            teachers = [
                TeacherSpec(
                    name=teacher.name,
                    specializations=list(teacher.subjects),
                    max_weekly_periods=teacher.max_weekly_periods,
                    availability=list(teacher.availability) if teacher.availability else None,
                )
                for teacher in payload.teachers
            ]

            days_per_week = payload.days_per_week
            periods_per_day = payload.periods_per_day
            constraints = payload.constraints.model_dump()
            ai_interpretation = None

            # ── AI-assisted interpretation of a free-text request ────────────
            if payload.natural_language_request:
                ai_interpretation = interpret_schedule_request(
                    payload.natural_language_request,
                    {
                        "grade_levels": sorted({s.grade_level for s in sections}),
                        "programs": sorted({s.program for s in sections}),
                    },
                )
                for key, value in ai_interpretation["constraints"].items():
                    constraints[key] = value
                if ai_interpretation.get("days_per_week"):
                    days_per_week = ai_interpretation["days_per_week"]
                if ai_interpretation.get("periods_per_day"):
                    periods_per_day = ai_interpretation["periods_per_day"]
                if ai_interpretation.get("lunch_period"):
                    constraints["lunch_period"] = ai_interpretation["lunch_period"]

            self._update_job(job_id, progress=25)

            # ── Teacher allocation (per section, not global) ─────────────────
            allocation = allocate_teachers(sections, subjects, teachers)
            section_teacher = allocation.assignments
            self._update_job(job_id, progress=40)

            # ── Solve ────────────────────────────────────────────────────────
            lesson_frequency: dict[str, int] = {}
            for subject in subjects:
                lesson_frequency.setdefault(subject.title, subject.freq)
            solver_subjects = sorted(lesson_frequency)

            def _applies(subject: SubjectSpec, section: SectionSpec) -> bool:
                if subject.grade_level and subject.grade_level != section.grade_level:
                    return False
                return subject.program in (None, section.program)

            section_subjects = {
                section.id: sorted(
                    {
                        subject.title
                        for subject in subjects
                        if _applies(subject, section)
                    }
                )
                for section in sections
            }

            result = build_and_solve(
                sections=[section.id for section in sections],
                subjects=solver_subjects,
                lesson_frequency=lesson_frequency,
                days=list(range(days_per_week)),
                periods=list(range(1, periods_per_day + 1)),
                teacher_assignments={t.name: t.specializations for t in teachers},
                teacher_availability={
                    t.name: (t.availability or [True] * 40) for t in teachers
                },
                section_teacher=section_teacher if constraints["prevent_teacher_double_booking"] else {},
                section_subjects=section_subjects,
                no_consec_major=constraints["no_consec_major"],
                protect_lunch=constraints["protect_lunch"],
                lunch_period=constraints.get("lunch_period", 5),
                enforce_teacher_daily_cap=constraints["prevent_teacher_double_booking"],
                seed=payload.seed if payload.seed is not None else 42,
                max_time_in_seconds=60,
            )

            self._update_job(job_id, progress=70)

            # ── Rooms ────────────────────────────────────────────────────────
            rooms: dict[tuple[int, str], int] = {}
            if constraints["unique_rooms"] and result.schedule:
                rooms = assign_rooms(
                    result.schedule,
                    max_rooms=payload.max_rooms,
                    section_home_rooms={
                        section.id: section.home_room_id
                        for section in sections
                        if section.home_room_id
                    },
                )

            self._update_job(job_id, progress=85)

            # ── Verification ─────────────────────────────────────────────────
            room_conflicts = verify_room_conflicts(result.schedule, rooms)
            availability_violations = verify_availability(
                result.schedule,
                section_teacher,
                {t.name: (t.availability or [True] * 40) for t in teachers},
            )
            loads = compute_teacher_loads(result.schedule, section_teacher)
            compliance = verify_build_output(
                schedule=result.schedule,
                section_ids=[section.id for section in sections],
                lesson_frequency=lesson_frequency,
                section_subjects=section_subjects,
                teachers=teachers,
                section_teacher=section_teacher,
            )

            conflicts: list[BuildConflict] = [
                BuildConflict(
                    code="ROOM_CONFLICT",
                    message=message,
                    suggested_action="Run the conflict center auto-resolve or swap the room manually.",
                )
                for message in room_conflicts
            ]
            for message in availability_violations:
                conflicts.append(
                    BuildConflict(
                        code="AVAILABILITY",
                        message=message,
                        suggested_action="Move the class to a slot inside the teacher's availability mask.",
                    )
                )
            for message in compliance["violations"]:
                conflicts.append(
                    BuildConflict(
                        code="DEPED_COMPLIANCE",
                        message=message,
                        severity="error",
                        suggested_action="Correct the schedule before publishing it.",
                    )
                )
            for _section_id, subject_name, _req in result.unassigned:
                conflicts.append(
                    BuildConflict(
                        code="UNASSIGNED_SUBJECT",
                        message=(
                            f"Subject '{subject_name}' could not be scheduled automatically. "
                            "Use Manual Override to place it."
                        ),
                        suggested_action="Open the Manual Override panel and assign a slot manually.",
                    )
                )

            required_periods = sum(
                lesson_frequency.get(title, 0)
                for section in sections
                for title in section_subjects[section.id]
            )
            completion = (
                round(100.0 * len(result.schedule) / required_periods, 2)
                if required_periods
                else 0.0
            )

            artifact = BuildArtifact(
                total_classes=len(result.schedule),
                solve_seconds=result.elapsed,
                peak_memory_mb=round(peak_rss["value"], 2),
                status_label=result.status_label,
                scheduled_classes=[
                    ScheduledClass(
                        section_id=section_id,
                        subject=subject,
                        day=day,
                        period=period,
                        room=rooms.get((section_id, subject)),
                        teacher=section_teacher.get((section_id, subject)),
                    )
                    for section_id, subject, day, period in result.schedule
                ],
                conflicts=conflicts,
                unassigned=[
                    {"section_id": sid, "subject": subject, "required_freq": req}
                    for sid, subject, req in result.unassigned
                ],
                metrics={
                    "peak_memory_mb": round(peak_rss["value"], 2),
                    "completion_pct": completion,
                    "required_class_periods": required_periods,
                    "room_conflict_count": len(room_conflicts),
                    "availability_violation_count": len(availability_violations),
                    "deped_compliance": compliance,
                    "teacher_loads": loads,
                    "max_teacher_weekly_load": max(
                        (load["weekly_periods"] for load in loads.values()), default=0
                    ),
                    "max_teacher_daily_load": max(
                        (load["max_daily_periods"] for load in loads.values()), default=0
                    ),
                },
                allocation=summarize_allocation(allocation),
                ai_interpretation=ai_interpretation,
            )

            self._persist_entries(job_id, payload, artifact)
            self._persist_conflicts(payload.tenant_id, conflicts)

            self._update_job(
                job_id,
                status=BuildStatus.succeeded.value,
                artifact=artifact.model_dump(),
                error=None,
                progress=100,
            )

        except Exception as exc:  # pragma: no cover
            self._update_job(
                job_id,
                status=BuildStatus.failed.value,
                error=str(exc),
                progress=100,
            )
        finally:
            stop_event.set()
            sampler_thread.join(timeout=2)

    # ──────────────────────────────────────────────────────────
    #  PERSISTENCE
    # ──────────────────────────────────────────────────────────

    def _persist_entries(
        self,
        job_id: str,
        payload: BuildJobCreateRequest,
        artifact: BuildArtifact,
    ) -> None:
        """Store generated classes as pending entries so finalize/SF-7 work."""
        with SessionLocal() as db:
            db.query(ScheduleEntry).filter(
                ScheduleEntry.tenant_id == payload.tenant_id,
                ScheduleEntry.job_id == job_id,
            ).delete(synchronize_session=False)

            subject_rows = {
                row.title: row
                for row in db.query(Subject)
                .filter(Subject.tenant_id == payload.tenant_id)
                .all()
            }
            faculty_rows = {
                row.name: row
                for row in db.query(Faculty)
                .filter(Faculty.tenant_id == payload.tenant_id)
                .all()
            }
            room_ids = {
                row.id
                for row in db.query(Room)
                .filter(Room.tenant_id == payload.tenant_id)
                .all()
            }
            section_grade = {section.id: section.grade_level for section in payload.sections}
            section_name = {section.id: section.name for section in payload.sections}

            for item in artifact.scheduled_classes:
                subject = subject_rows.get(item.subject)
                if subject is None:
                    # Create the subject so the entry is never lost.
                    subject = Subject(
                        code=item.subject[:10].upper().replace(" ", "_"),
                        title=item.subject,
                        units=1,
                        year_level=section_grade.get(item.section_id, "Grade 7"),
                        required_hours_per_week=1,
                        tenant_id=payload.tenant_id,
                    )
                    db.add(subject)
                    db.flush()
                    subject_rows[item.subject] = subject

                faculty = faculty_rows.get(item.teacher) if item.teacher else None
                db.add(
                    ScheduleEntry(
                        subject_id=subject.id,
                        faculty_id=faculty.id if faculty else None,
                        room_id=item.room if item.room in room_ids else None,
                        section_name=section_name.get(item.section_id, str(item.section_id)),
                        day_of_week=item.day,
                        time_slot=item.period,
                        status="pending",
                        job_id=job_id,
                        tenant_id=payload.tenant_id,
                    )
                )
            db.commit()

    def _persist_conflicts(self, tenant_id: str, conflicts: list[BuildConflict]) -> None:
        if not conflicts:
            return
        with SessionLocal() as db:
            for conflict in conflicts:
                db.add(
                    ConflictLog(
                        conflict_type=conflict.code,
                        severity="error" if conflict.severity == "error" else "warning",
                        message=conflict.message,
                        affected_entries=[],
                        tenant_id=tenant_id,
                    )
                )
            db.commit()

    # ──────────────────────────────────────────────────────────
    #  HELPERS
    # ──────────────────────────────────────────────────────────

    def _update_job(self, job_id: str, **kwargs) -> None:
        with SessionLocal() as db:
            db_job = db.query(BuildJob).filter(BuildJob.id == job_id).first()
            if not db_job:
                return
            for key, value in kwargs.items():
                setattr(db_job, key, value)
            db_job.updated_at = datetime.now(timezone.utc)
            db.commit()

    def _to_schema(self, db_job: BuildJob) -> BuildJobResponse:
        return BuildJobResponse(
            job_id=db_job.id,
            status=BuildStatus(db_job.status),
            created_at=db_job.created_at,
            updated_at=db_job.updated_at,
            progress=db_job.progress,
            error=db_job.error,
            artifact=BuildArtifact(**db_job.artifact) if db_job.artifact else None,
        )


build_job_service = BuildJobService()
