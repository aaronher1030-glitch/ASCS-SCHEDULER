"""
saas_backend/app/services/evaluation.py

The paper's evaluation protocol, implemented as code.

It runs N independent trials of the full pipeline (teacher allocation -> CP-SAT
timetabling -> room assignment -> DepEd verification) on a frozen dataset and
computes exactly the parameters in the Statement of the Problem:

  1. number of sections
  2. number of divisions (curricular programs)
  3. number of core subjects
  4. number of specialised subjects
  5. teachers' workloads
  6. time availability
  7. lesson frequency per subject
  8. room conflict prevention
  +  schedule generation time (seconds), mean and sample standard deviation

Each trial uses a different solver seed (1..N) so the ten observations are
independent replicates rather than ten copies of the same run.
"""
from __future__ import annotations

import csv
import io
import math
import statistics
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.models.entities import Faculty, Room, Section, Subject
from app.services.curriculum import (
    CORE_SUBJECTS,
    GRADE_LEVELS,
    PROGRAMS,
    curriculum_for,
)
from app.services.curriculum_verifier import (
    MATATAG_REQUIRED,
    MAX_TEACHER_PERIODS_PER_DAY,
    verify_schedule,
)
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
    _teacher_can_teach,
    allocate_teachers,
)

# Two-tailed t critical values, 95% confidence.
_T95 = {
    1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571,
    6: 2.447, 7: 2.365, 8: 2.306, 9: 2.262, 10: 2.228,
    11: 2.201, 12: 2.179, 13: 2.160, 14: 2.145, 15: 2.131,
    16: 2.120, 17: 2.110, 18: 2.101, 19: 2.093, 20: 2.086,
    21: 2.080, 22: 2.074, 23: 2.069, 24: 2.064, 25: 2.060,
    26: 2.056, 27: 2.052, 28: 2.048, 29: 2.045, 30: 2.042,
}

# Subjects that need a specialised room, and the room type they need.
SUBJECT_ROOM_TYPE = {
    "Science": "science_lab",
    "TLE": "tle_workshop",
    "Specialization": "tle_workshop",
    "Robotics": "computer_lab",
    "Research": "computer_lab",
    "Arts Specialization": "arts_room",
    "Sports Specialization": "gym",
}


# ──────────────────────────────────────────────────────────────────────────────
#  CONFIG + DATASET
# ──────────────────────────────────────────────────────────────────────────────

@dataclass
class EvalConfig:
    grade_levels: list[str] = field(default_factory=lambda: list(GRADE_LEVELS))
    programs: list[str] | None = None
    trials: int = 10
    days_per_week: int = 5
    periods_per_day: int = 10
    max_time_in_seconds: int = 60
    seed_start: int = 1
    accuracy_target: float = 95.0
    time_target_seconds: float = 60.0
    # Only used when the database has no sections for a grade.
    sections_per_grade: dict[str, int] = field(
        default_factory=lambda: {"Grade 7": 30, "Grade 8": 30, "Grade 9": 35, "Grade 10": 30}
    )


@dataclass
class EvalDataset:
    sections: list[SectionSpec]
    subjects: list[SubjectSpec]
    teachers: list[TeacherSpec]
    room_pool: list[int]
    room_types: dict[int, str]
    section_home_rooms: dict[int, int]
    subject_room_requirements: dict[str, str]
    source: dict[str, Any] = field(default_factory=dict)


def _synthetic_teachers(subjects: list[SubjectSpec], sections: list[SectionSpec]) -> list[TeacherSpec]:
    """Create a balanced, deterministic teacher roster for a subject set."""
    teachers: list[TeacherSpec] = []
    for subject in subjects:
        demand = subject.freq * len(sections)
        needed = max(1, math.ceil(demand / 30))
        for index in range(1, needed + 1):
            teachers.append(
                TeacherSpec(
                    name=f"T-{subject.title.replace(' ', '')}-{index}",
                    specializations=[subject.title],
                    max_weekly_periods=30,
                )
            )
    return teachers


def _program_default(program: str) -> str:
    return (program or "Regular").strip() or "Regular"


def build_dataset_from_db(
    db: Session,
    tenant_id: str,
    config: EvalConfig,
) -> EvalDataset:
    """Load the frozen evaluation dataset from the school catalogs."""
    grades = [g for g in config.grade_levels if g in GRADE_LEVELS]
    if not grades:
        raise ValueError(f"No valid grade levels. Expected a subset of {GRADE_LEVELS}.")

    programs_filter = config.programs or None
    source: dict[str, Any] = {"sections": "database", "subjects": "database",
                              "teachers": "database", "rooms": "database"}

    # ── Sections ──────────────────────────────────────────────────────────────
    q = db.query(Section).filter(Section.tenant_id == tenant_id, Section.grade_level.in_(grades))
    if programs_filter:
        q = q.filter(Section.program.in_(programs_filter))
    db_sections = q.order_by(Section.grade_level, Section.name).all()

    sections: list[SectionSpec] = []
    if db_sections:
        for row in db_sections:
            sections.append(
                SectionSpec(
                    id=row.id,
                    name=row.name,
                    grade_level=row.grade_level,
                    program=_program_default(row.program),
                    specialization=getattr(row, "specialization", None),
                    adviser=getattr(row, "adviser", None),
                    home_room_id=row.room_id,
                )
            )
    else:
        source["sections"] = "template"
        next_id = 1
        for grade in grades:
            count = config.sections_per_grade.get(grade, 30)
            for index in range(1, count + 1):
                if index <= 3:
                    program = "STE"
                elif index <= 7:
                    program = "TVE"
                else:
                    program = "Regular"
                if programs_filter and program not in programs_filter:
                    program = programs_filter[0]
                sections.append(
                    SectionSpec(
                        id=next_id,
                        name=f"{grade.replace(' ', '')}-S{index:02d}",
                        grade_level=grade,
                        program=program,
                    )
                )
                next_id += 1

    # ── Subjects ──────────────────────────────────────────────────────────────
    db_subjects = (
        db.query(Subject)
        .filter(Subject.tenant_id == tenant_id, Subject.year_level.in_(grades))
        .order_by(Subject.year_level, Subject.code)
        .all()
    )

    subjects: list[SubjectSpec] = []
    if db_subjects:
        seen_rows: set[tuple[str, str]] = set()
        for row in db_subjects:
            key = (row.title, row.year_level)
            if key in seen_rows:
                continue
            seen_rows.add(key)
            subjects.append(
                SubjectSpec(
                    title=row.title,
                    freq=row.required_hours_per_week,
                    subject_type=getattr(row, "subject_type", "core") or "core",
                    program=getattr(row, "program", None),
                    code=row.code,
                    grade_level=row.year_level,
                )
            )
    else:
        source["subjects"] = "curriculum"
        seen_titles: set[tuple[str, str]] = set()
        for grade in grades:
            for program in (programs_filter or ["Regular"]):
                for item in curriculum_for(grade, program):
                    key = (item.title, grade)
                    if key in seen_titles:
                        continue
                    seen_titles.add(key)
                    subjects.append(
                        SubjectSpec(
                            title=item.title,
                            freq=item.freq,
                            subject_type=item.subject_type,
                            program=item.program,
                            code=item.code,
                            grade_level=grade,
                        )
                    )

    # Guarantee the MATATAG core set exists when the catalog is empty (the
    # template dataset path). With a real school catalog the school's own
    # subjects and frequencies are authoritative.
    if source["subjects"] != "database":
        existing = {(s.title, s.grade_level) for s in subjects}
        for grade in grades:
            for code, title, freq in CORE_SUBJECTS:
                if (title, grade) in existing:
                    continue
                subjects.append(
                    SubjectSpec(
                        title=title,
                        freq=freq,
                        subject_type="core",
                        program=None,
                        code=code,
                        grade_level=grade,
                    )
                )

    subjects.sort(key=lambda s: (s.grade_level or "", s.title))

    # ── Teachers ──────────────────────────────────────────────────────────────
    db_teachers = (
        db.query(Faculty)
        .filter(Faculty.tenant_id == tenant_id)
        .order_by(Faculty.name)
        .all()
    )
    teachers: list[TeacherSpec] = []
    if db_teachers:
        for row in db_teachers:
            teachers.append(
                TeacherSpec(
                    name=row.name,
                    specializations=list(getattr(row, "subject_specializations", []) or []),
                    max_weekly_periods=getattr(row, "max_weekly_periods", 30) or 30,
                    availability=list(row.binary_availability_mask or [True] * 40),
                )
            )
    else:
        source["teachers"] = "synthetic"
        teachers = _synthetic_teachers(subjects, sections)

    # ── Rooms ─────────────────────────────────────────────────────────────────
    db_rooms = (
        db.query(Room)
        .filter(Room.tenant_id == tenant_id, Room.is_available.is_(True))
        .order_by(Room.id)
        .all()
    )
    room_pool: list[int] = []
    room_types: dict[int, str] = {}
    if db_rooms:
        for row in db_rooms:
            room_pool.append(row.id)
            room_types[row.id] = getattr(row, "room_type", "home_room") or "home_room"
    else:
        source["rooms"] = "synthetic"
        next_room = 1
        for section in sections:
            room_pool.append(next_room)
            room_types[next_room] = "home_room"
            section.home_room_id = next_room
            next_room += 1
        for required_type in sorted(set(SUBJECT_ROOM_TYPE.values())):
            room_pool.append(next_room)
            room_types[next_room] = required_type
            next_room += 1

    section_home_rooms: dict[int, int] = {}
    for index, section in enumerate(sections):
        if section.home_room_id and section.home_room_id in room_pool:
            section_home_rooms[section.id] = section.home_room_id
        elif room_pool:
            section_home_rooms[section.id] = room_pool[index % len(room_pool)]

    return EvalDataset(
        sections=sections,
        subjects=subjects,
        teachers=teachers,
        room_pool=room_pool,
        room_types=room_types,
        section_home_rooms=section_home_rooms,
        subject_room_requirements=dict(SUBJECT_ROOM_TYPE),
        source=source,
    )


# ──────────────────────────────────────────────────────────────────────────────
#  STATISTICS
# ──────────────────────────────────────────────────────────────────────────────

def _describe(values: list[float]) -> dict[str, Any]:
    clean = [float(v) for v in values if v is not None]
    if not clean:
        return {"n": 0, "mean": None, "sd": None, "min": None, "max": None, "ci95": None}
    n = len(clean)
    mean = statistics.fmean(clean)
    sd = statistics.stdev(clean) if n > 1 else 0.0
    if n > 1:
        t = _T95.get(n - 1, 1.96)
        margin = t * sd / math.sqrt(n)
        ci = [round(mean - margin, 4), round(mean + margin, 4)]
    else:
        ci = [round(mean, 4), round(mean, 4)]
    return {
        "n": n,
        "mean": round(mean, 4),
        "sd": round(sd, 4),
        "min": round(min(clean), 4),
        "max": round(max(clean), 4),
        "ci95": ci,
    }


# ──────────────────────────────────────────────────────────────────────────────
#  PER-TRIAL METRICS
# ──────────────────────────────────────────────────────────────────────────────

def _pct(numerator: int, denominator: int) -> float:
    if denominator <= 0:
        return 100.0
    return round(100.0 * numerator / denominator, 4)


def _evaluate_trial(
    dataset: EvalDataset,
    section_subjects: dict[int, list[str]],
    schedule: list[tuple[int, str, int, int]],
    section_teacher: dict[tuple[int, str], str],
    rooms: dict[tuple[int, str], int],
    elapsed: float,
    status_label: str,
) -> dict[str, Any]:
    section_by_id = {s.id: s for s in dataset.sections}
    freq_by_title = {s.title: s.freq for s in dataset.subjects}
    type_by_title = {s.title: s.subject_type for s in dataset.subjects}

    # Applicable pairs per section (exactly the set the solver was given).
    applicable: list[tuple[int, str]] = [
        (section.id, title)
        for section in dataset.sections
        for title in section_subjects.get(section.id, [])
    ]

    counts: dict[tuple[int, str], int] = {}
    for section_id, subject, _day, _period in schedule:
        counts[(section_id, subject)] = counts.get((section_id, subject), 0) + 1

    # 1. Sections
    scheduled_sections = {sid for sid, _sub, _d, _p in schedule}
    sections_required = len(dataset.sections)
    sections_accuracy = _pct(len(scheduled_sections & set(section_by_id)), sections_required)

    # 2. Divisions (programs represented)
    required_programs = {s.program for s in dataset.sections}
    scheduled_programs = {
        section_by_id[sid].program for sid in scheduled_sections if sid in section_by_id
    }
    divisions_accuracy = _pct(len(scheduled_programs), len(required_programs))

    # 3 & 4. Core / specialised subject coverage
    core_pairs = [(sid, title) for sid, title in applicable if type_by_title.get(title) == "core"]
    spec_pairs = [(sid, title) for sid, title in applicable if type_by_title.get(title) == "specialized"]
    core_met = sum(1 for pair in core_pairs if counts.get(pair, 0) > 0)
    spec_met = sum(1 for pair in spec_pairs if counts.get(pair, 0) > 0)

    # 5. Teacher workload compliance
    loads = compute_teacher_loads(schedule, section_teacher)
    max_weekly = {t.name: t.max_weekly_periods for t in dataset.teachers}
    active = {name: load for name, load in loads.items() if load["weekly_periods"] > 0}
    compliant = sum(
        1
        for name, load in active.items()
        if load["weekly_periods"] <= max_weekly.get(name, 30)
        and load["max_daily_periods"]
        <= max(1, -(-max_weekly.get(name, 30) // 5))
    )
    workload_accuracy = _pct(compliant, len(active))

    # 6. Time availability
    availability_violations = verify_availability(
        schedule,
        section_teacher,
        {t.name: (t.availability or [True] * 40) for t in dataset.teachers},
    )
    availability_accuracy = _pct(
        max(0, len(schedule) - len(availability_violations)), len(schedule)
    )

    # 7. Lesson frequency
    frequency_met = sum(
        1 for pair in applicable if counts.get(pair, 0) == freq_by_title.get(pair[1], 0)
    )
    frequency_accuracy = _pct(frequency_met, len(applicable))

    # Completion
    required_periods = sum(freq_by_title.get(title, 0) for _sid, title in applicable)
    completion = _pct(len(schedule), required_periods)

    # 8. Room conflicts
    room_conflicts = verify_room_conflicts(schedule, rooms)
    room_conflict_free = 1 if not room_conflicts else 0

    # DepEd verifier (flag ceremony, double booking, section conflicts, frequency)
    compliance = verify_schedule(
        schedule=schedule,
        sections=[s.id for s in dataset.sections],
        teacher_assignments={
            t.name: sorted({title for (sid, title), teacher in section_teacher.items() if teacher == t.name})
            for t in dataset.teachers
        },
        section_teacher=section_teacher,
        required_overrides=freq_by_title,
        section_requirements={
            sid: {title: freq_by_title.get(title, 0) for title in titles}
            for sid, titles in section_subjects.items()
        },
    )

    return {
        "sections_accuracy": sections_accuracy,
        "divisions_accuracy": divisions_accuracy,
        "core_subjects_accuracy": _pct(core_met, len(core_pairs)),
        "specialized_subjects_accuracy": _pct(spec_met, len(spec_pairs)),
        "teacher_workload_accuracy": workload_accuracy,
        "time_availability_accuracy": availability_accuracy,
        "lesson_frequency_accuracy": frequency_accuracy,
        "room_conflict_free": room_conflict_free,
        "completion_pct": completion,
        "generation_seconds": round(elapsed, 4),
        "status_label": status_label,
        "assigned_class_periods": len(schedule),
        "required_class_periods": required_periods,
        "room_conflict_count": len(room_conflicts),
        "availability_violation_count": len(availability_violations),
        "deped_violation_count": compliance["violation_count"],
        "teachers_used": len(active),
        "max_teacher_weekly_load": max((l["weekly_periods"] for l in active.values()), default=0),
        "max_teacher_daily_load": max((l["max_daily_periods"] for l in active.values()), default=0),
    }


# ──────────────────────────────────────────────────────────────────────────────
#  RUNNER
# ──────────────────────────────────────────────────────────────────────────────

_HARD_METRICS = [
    "sections_accuracy",
    "divisions_accuracy",
    "core_subjects_accuracy",
    "specialized_subjects_accuracy",
    "teacher_workload_accuracy",
    "time_availability_accuracy",
    "lesson_frequency_accuracy",
]


def _summarize(trials: list[dict[str, Any]]) -> dict[str, Any]:
    summary = {
        key: _describe([t[key] for t in trials])
        for key in (*_HARD_METRICS, "completion_pct", "generation_seconds")
    }
    conflict_free = sum(t["room_conflict_free"] for t in trials)
    summary["room_conflict_prevention"] = {
        "conflict_free_trials": conflict_free,
        "total_trials": len(trials),
        "percentage": round(100.0 * conflict_free / len(trials), 4) if trials else 0.0,
    }
    return summary


def _grade_subset(dataset: EvalDataset, grade_level: str) -> EvalDataset:
    """Restrict the dataset to one grade level (the paper's unit of evaluation)."""
    sections = [s for s in dataset.sections if s.grade_level == grade_level]
    section_ids = {s.id for s in sections}
    subjects = [
        s for s in dataset.subjects
        if s.grade_level in (None, grade_level)
    ]
    titles = {s.title for s in subjects}
    teachers = [
        t for t in dataset.teachers
        if not t.specializations or titles & set(t.specializations)
    ]
    return EvalDataset(
        sections=sections,
        subjects=subjects,
        teachers=teachers or dataset.teachers,
        room_pool=dataset.room_pool,
        room_types=dataset.room_types,
        section_home_rooms={
            sid: room for sid, room in dataset.section_home_rooms.items() if sid in section_ids
        },
        subject_room_requirements=dataset.subject_room_requirements,
        source=dataset.source,
    )


def run_trials(dataset: EvalDataset, config: EvalConfig) -> dict[str, Any]:
    """
    Run ``config.trials`` independent solves for every grade level.

    The paper records results separately per grade level, so each grade is
    solved and scored on its own, then the trials are pooled for the overall
    mean and sample standard deviation.
    """
    if not dataset.sections:
        raise ValueError("Evaluation dataset has no sections.")
    if config.trials < 1:
        raise ValueError("trials must be >= 1.")

    grade_levels = sorted({s.grade_level for s in dataset.sections})
    days = list(range(config.days_per_week))
    periods = list(range(1, config.periods_per_day + 1))

    all_trials: list[dict[str, Any]] = []
    per_grade: dict[str, Any] = {}
    allocation_summary: dict[str, Any] = {}

    for grade_level in grade_levels:
        grade_dataset = _grade_subset(dataset, grade_level)
        if not grade_dataset.sections:
            continue

        lesson_frequency: dict[str, int] = {}
        for subject in grade_dataset.subjects:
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
                    for subject in grade_dataset.subjects
                    if _applies(subject, section)
                }
            )
            for section in grade_dataset.sections
        }

        allocation = allocate_teachers(
            sections=grade_dataset.sections,
            subjects=grade_dataset.subjects,
            teachers=grade_dataset.teachers,
        )
        section_teacher = allocation.assignments
        allocation_summary[grade_level] = {
            "assigned_pairs": len(allocation.assignments),
            "teachers_used": sum(1 for load in allocation.loads.values() if load > 0),
            "unallocated": allocation.unallocated,
            "overloaded": allocation.overloaded,
            "warnings": allocation.warnings,
        }

        grade_trials: list[dict[str, Any]] = []
        for trial_index in range(config.trials):
            seed = config.seed_start + trial_index
            result = build_and_solve(
                sections=[s.id for s in grade_dataset.sections],
                subjects=solver_subjects,
                lesson_frequency=lesson_frequency,
                days=days,
                periods=periods,
                teacher_assignments={
                    t.name: t.specializations for t in grade_dataset.teachers
                },
                teacher_availability={
                    t.name: (t.availability or [True] * 40)
                    for t in grade_dataset.teachers
                },
                teacher_max_weekly={
                    t.name: t.max_weekly_periods for t in grade_dataset.teachers
                },
                section_teacher=section_teacher,
                section_subjects=section_subjects,
                protect_lunch=True,
                no_consec_major=True,
                seed=seed,
                max_time_in_seconds=config.max_time_in_seconds,
            )

            rooms = assign_rooms(
                result.schedule,
                max_rooms=max(grade_dataset.room_pool) if grade_dataset.room_pool else 35,
                room_type_map=grade_dataset.room_types,
                subject_room_requirements=grade_dataset.subject_room_requirements,
                section_home_rooms=grade_dataset.section_home_rooms,
                room_pool=grade_dataset.room_pool,
            )

            metrics = _evaluate_trial(
                grade_dataset,
                section_subjects,
                result.schedule,
                section_teacher,
                rooms,
                result.elapsed,
                result.status_label,
            )
            metrics["trial"] = trial_index + 1
            metrics["seed"] = seed
            metrics["grade_level"] = grade_level
            metrics["unassigned_pairs"] = len(result.unassigned)
            metrics["solver_conflicts"] = list(result.conflict_iis)
            grade_trials.append(metrics)

        grade_summary = _summarize(grade_trials)
        per_grade[grade_level] = {
            "dataset": {
                "sections": len(grade_dataset.sections),
                "subjects": len(grade_dataset.subjects),
                "teachers": len(grade_dataset.teachers),
                "rooms": len(grade_dataset.room_pool),
                "programs": sorted({s.program for s in grade_dataset.sections}),
            },
            "allocation": allocation_summary[grade_level],
            "trials": grade_trials,
            "summary": grade_summary,
        }
        all_trials.extend(grade_trials)

    if not all_trials:
        raise ValueError("Evaluation produced no trials.")

    summary = _summarize(all_trials)

    effective = (
        all(
            summary[key]["mean"] is not None
            and summary[key]["mean"] >= config.accuracy_target
            for key in _HARD_METRICS
        )
        and summary["room_conflict_prevention"]["percentage"] == 100.0
    )
    efficient = (
        summary["generation_seconds"]["mean"] is not None
        and summary["generation_seconds"]["mean"] <= config.time_target_seconds
    )

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "config": {
            "grade_levels": config.grade_levels,
            "programs": config.programs,
            "trials": config.trials,
            "days_per_week": config.days_per_week,
            "periods_per_day": config.periods_per_day,
            "max_time_in_seconds": config.max_time_in_seconds,
            "seed_start": config.seed_start,
            "accuracy_target": config.accuracy_target,
            "time_target_seconds": config.time_target_seconds,
        },
        "dataset": {
            "sections": len(dataset.sections),
            "subjects": len(dataset.subjects),
            "teachers": len(dataset.teachers),
            "rooms": len(dataset.room_pool),
            "source": dataset.source,
            "grade_levels": grade_levels,
            "programs": sorted({s.program for s in dataset.sections}),
        },
        "allocation": allocation_summary,
        "per_grade": per_grade,
        "trials": all_trials,
        "summary": summary,
        "verdict": {
            "effective": effective,
            "efficient": efficient,
            "criteria": {
                "mean_accuracy_at_least": config.accuracy_target,
                "room_conflict_free_percent": 100.0,
                "mean_generation_seconds_at_most": config.time_target_seconds,
            },
        },
    }


def report_to_csv(report: dict[str, Any]) -> str:
    """Flatten per-trial metrics into CSV for the appendix."""
    trials = report.get("trials") or []
    if not trials:
        return ""
    fieldnames = list(trials[0].keys())
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=fieldnames, extrasaction="ignore")
    writer.writeheader()
    for row in trials:
        flat = {k: ("" if v is None else v) for k, v in row.items()}
        writer.writerow(flat)
    return buffer.getvalue()
