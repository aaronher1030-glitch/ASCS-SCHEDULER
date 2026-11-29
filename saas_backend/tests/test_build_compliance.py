from app.schemas.build_jobs import BuildJobCreateRequest
from app.services import build_jobs
from app.services.build_jobs import BuildJobService, verify_build_output
from app.services.scheduler_core import SolveResult
from app.services.teacher_allocator import TeacherSpec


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


def test_verify_build_output_detects_missing_weekly_periods():
    result = verify_build_output(
        schedule=[(1, "English", 0, 2)],
        section_ids=[1],
        lesson_frequency={"English": 2},
        section_subjects={1: ["English"]},
        teachers=[],
        section_teacher={},
    )
    assert result["valid"] is False
    assert any("required ≥2" in violation for violation in result["violations"])


def test_verify_build_output_detects_teacher_double_booking():
    result = verify_build_output(
        schedule=[(1, "English", 0, 2), (2, "English", 0, 2)],
        section_ids=[1, 2],
        lesson_frequency={"English": 1},
        section_subjects={1: ["English"], 2: ["English"]},
        teachers=[TeacherSpec(name="Teacher A", specializations=["English"])],
        section_teacher={(1, "English"): "Teacher A", (2, "English"): "Teacher A"},
    )
    assert result["valid"] is False
    assert any("DOUBLE-BOOK" in violation for violation in result["violations"])


def test_run_job_verifies_before_persisting_entries(monkeypatch):
    events = []
    persisted = {}
    payload = BuildJobCreateRequest(
        tenant_id="default-tenant",
        school_id="bsanhs-001",
        school_name="Benigno S. Aquino National High School",
        school_year="2026-2027",
        sections=[{"id": 1, "name": "STE A", "grade_level": "Grade 10", "program": "STE"}],
        subjects=[{"name": "English", "freq": 1}],
        teachers=[{"name": "Teacher A", "subjects": ["English"]}],
        constraints={"unique_rooms": False},
    )
    service = BuildJobService()
    monkeypatch.setattr(
        service,
        "_update_job",
        lambda job_id, **kwargs: events.append(("update", kwargs.get("status"))),
    )
    monkeypatch.setattr(
        build_jobs,
        "build_and_solve",
        lambda **kwargs: SolveResult(
            schedule=[(1, "English", 0, 1)],
            unassigned=[],
            elapsed=0.01,
        ),
    )
    real_verify = build_jobs.verify_build_output

    def record_verification(**kwargs):
        events.append("verify")
        return real_verify(**kwargs)

    monkeypatch.setattr(build_jobs, "verify_build_output", record_verification)

    def record_persistence(job_id, request, artifact):
        events.append("persist")
        persisted["artifact"] = artifact

    monkeypatch.setattr(service, "_persist_entries", record_persistence)
    monkeypatch.setattr(
        service,
        "_persist_conflicts",
        lambda tenant_id, conflicts: events.append("conflicts"),
    )

    try:
        service._run_job("job-1", payload)
    finally:
        service._executor.shutdown(wait=True)

    assert events.index("verify") < events.index("persist")
    artifact = persisted["artifact"]
    assert artifact.metrics["deped_compliance"]["valid"] is False
    assert any(conflict.code == "DEPED_COMPLIANCE" for conflict in artifact.conflicts)
    assert ("update", "succeeded") in events
