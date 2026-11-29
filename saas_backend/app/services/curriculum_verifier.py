"""
saas_backend/app/services/curriculum_verifier.py

DepEd curriculum compliance verifier.
Validates generated schedules against:
  - RA 8491 (Monday flag ceremony)
  - DepEd Order 005, s. 2024 (teacher daily load cap)
  - DepEd Order 010/012, s. 2024 MATATAG Curriculum (weekly period allocations)
"""
from __future__ import annotations

# ── MATATAG Weekly Period Requirements ────────────────────────────────────────
MATATAG_REQUIRED: dict[str, int] = {
    "English": 5,
    "Mathematics": 5,
    "Math": 5,
    "Science": 5,
    "Filipino": 4,
    "Araling Panlipunan": 4,
    "AP": 4,
    "MAPEH": 4,
    "TLE": 4,
    "Technology and Livelihood Education": 4,
    "EsP": 3,
    "Edukasyon sa Pagpapakatao": 3,
    "HGP": 1,
    "Homeroom Guidance Program": 1,
}

# Subjects considered "major" for back-to-back penalty
MAJOR_SUBJECTS: set[str] = {"English", "Mathematics", "Math", "Science"}

# DepEd hard blocks: (day, period) pairs that must remain free
# day=0 → Monday, period=1 → first period (flag ceremony)
DEPED_HARD_BLOCKS: list[tuple[int, int]] = [(0, 1)]

MAX_TEACHER_PERIODS_PER_DAY = 6  # DepEd Order 005, s. 2024


# ── Step 1: Flag Ceremony ─────────────────────────────────────────────────────
def check_flag_ceremony(
    schedule: list[tuple[int, str, int, int]],
) -> list[str]:
    """
    Monday=0, Period=1 must be empty of academic subjects (RA 8491).
    Returns list of violation strings.
    """
    violations: list[str] = []
    for section_id, subject, day, period in schedule:
        if day == 0 and period == 1:
            violations.append(
                f"VIOLATION RA8491: Section {section_id} has '{subject}' "
                f"at Monday Period 1 (flag ceremony slot)."
            )
    return violations


# ── Step 2: Weekly Frequency ──────────────────────────────────────────────────
def check_weekly_frequency(
    schedule: list[tuple[int, str, int, int]],
    sections: list[int],
    required_overrides: dict[str, int] | None = None,
    section_requirements: dict[int, dict[str, int]] | None = None,
) -> list[str]:
    """
    Verify each section meets MATATAG weekly period requirements.
    DO 010/012, s. 2024.

    ``section_requirements`` supplies the exact per-section requirement map
    (subject -> periods) so subjects that do not apply to a section's program
    are not reported as missing.
    """
    required = {**MATATAG_REQUIRED, **(required_overrides or {})}
    violations: list[str] = []

    for section_id in sections:
        subject_counts: dict[str, int] = {}
        for sid, subject, day, period in schedule:
            if sid == section_id:
                subject_counts[subject] = subject_counts.get(subject, 0) + 1

        section_required = (
            section_requirements.get(section_id, required)
            if section_requirements is not None
            else required
        )
        for subject, min_periods in section_required.items():
            actual = subject_counts.get(subject, 0)
            if actual < min_periods:
                violations.append(
                    f"Section {section_id}: '{subject}' has {actual} periods "
                    f"(required \u2265{min_periods}) \u2014 DO 010/012 s.2024 violation."
                )
    return violations


# ── Step 3: Teacher Daily Load ────────────────────────────────────────────────
def check_teacher_daily_load(
    schedule: list[tuple[int, str, int, int]],
    teacher_assignments: dict[str, list[str]],
    max_periods: int = MAX_TEACHER_PERIODS_PER_DAY,
    section_teacher: dict[tuple[int, str], str] | None = None,
    teacher_max_weekly: dict[str, int] | None = None,
) -> list[str]:
    """
    Teacher must not exceed their daily teaching-load ceiling.
    DepEd Order 005, s. 2024: max 6.0 hours (6 periods of 60 min) for the base
    load. When ``teacher_max_weekly`` is supplied, the daily ceiling is derived
    from each teacher's own weekly contract (7 periods/day for a 35-period
    load, and so on), so overload teachers are checked against their own cap.

    When ``section_teacher`` is supplied (per-section allocation), each class is
    attributed to exactly one teacher. Without it the legacy behaviour treats
    every teacher qualified for a subject as teaching all of its classes.
    """
    violations: list[str] = []
    day_names = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]
    weekly_caps = teacher_max_weekly or {}

    teacher_daily: dict[tuple[str, int], int] = {}
    if section_teacher:
        for section_id, subject, day, _period in schedule:
            teacher = section_teacher.get((section_id, subject))
            if not teacher:
                continue
            key = (teacher, day)
            teacher_daily[key] = teacher_daily.get(key, 0) + 1
    else:
        teacher_to_subjects: dict[str, set[str]] = {
            t: set(subs) for t, subs in teacher_assignments.items()
        }
        for _section_id, subject, day, _period in schedule:
            for teacher, t_subjects in teacher_to_subjects.items():
                if subject in t_subjects:
                    key = (teacher, day)
                    teacher_daily[key] = teacher_daily.get(key, 0) + 1

    for (teacher, day), count in teacher_daily.items():
        weekly_cap = weekly_caps.get(teacher)
        cap = max(1, -(-weekly_cap // 5)) if weekly_cap else max_periods
        if count > cap:
            day_name = day_names[day] if 0 <= day < len(day_names) else f"Day{day}"
            violations.append(
                f"Teacher '{teacher}' on {day_name}: {count} teaching periods "
                f"(max {cap}) \u2014 DO 005 s.2024 violation."
            )
    return violations


# ── Step 4: Teacher Double-Booking ────────────────────────────────────────────
def check_double_booking(
    schedule: list[tuple[int, str, int, int]],
    teacher_assignments: dict[str, list[str]],
    section_teacher: dict[tuple[int, str], str] | None = None,
) -> list[str]:
    """Teachers cannot teach two classes simultaneously."""
    violations: list[str] = []
    day_names = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]

    teacher_slots: dict[tuple[str, int, int], list[str]] = {}
    if section_teacher:
        for section_id, subject, day, period in schedule:
            teacher = section_teacher.get((section_id, subject))
            if not teacher:
                continue
            teacher_slots.setdefault((teacher, day, period), []).append(
                f"Section {section_id}/{subject}"
            )
    else:
        teacher_to_subjects: dict[str, set[str]] = {
            t: set(subs) for t, subs in teacher_assignments.items()
        }
        for section_id, subject, day, period in schedule:
            for teacher, t_subjects in teacher_to_subjects.items():
                if subject in t_subjects:
                    teacher_slots.setdefault((teacher, day, period), []).append(
                        f"Section {section_id}/{subject}"
                    )

    for (teacher, day, period), classes in teacher_slots.items():
        if len(classes) > 1:
            day_name = day_names[day] if 0 <= day < len(day_names) else f"Day{day}"
            violations.append(
                f"DOUBLE-BOOK: '{teacher}' {day_name} Period {period}: "
                f"{', '.join(classes)}"
            )
    return violations


# ── Step 5: Section Slot Conflicts ────────────────────────────────────────────
def check_section_conflicts(
    schedule: list[tuple[int, str, int, int]],
) -> list[str]:
    """A section cannot have two subjects in the same slot."""
    violations: list[str] = []
    day_names = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]

    slot_map: dict[tuple[int, int, int], list[str]] = {}
    for section_id, subject, day, period in schedule:
        key = (section_id, day, period)
        slot_map.setdefault(key, []).append(subject)

    for (section_id, day, period), subs in slot_map.items():
        if len(subs) > 1:
            day_name = day_names[day] if day < len(day_names) else f"Day{day}"
            violations.append(
                f"CONFLICT: Section {section_id} {day_name} Period {period} "
                f"has {len(subs)} subjects: {', '.join(subs)}"
            )
    return violations


# ── Full Verification Entry Point ─────────────────────────────────────────────
def verify_schedule(
    schedule: list[tuple[int, str, int, int]],
    sections: list[int],
    teacher_assignments: dict[str, list[str]] | None = None,
    max_teacher_periods_per_day: int = MAX_TEACHER_PERIODS_PER_DAY,
    required_overrides: dict[str, int] | None = None,
    section_teacher: dict[tuple[int, str], str] | None = None,
    section_requirements: dict[int, dict[str, int]] | None = None,
    teacher_max_weekly: dict[str, int] | None = None,
) -> dict:
    """
    Run all 5 DepEd compliance checks on a solved schedule.

    Returns:
        {
            "valid": bool,
            "violation_count": int,
            "violations": list[str],
            "checks": {
                "flag_ceremony": list[str],
                "weekly_frequency": list[str],
                "teacher_daily_load": list[str],
                "double_booking": list[str],
                "section_conflicts": list[str],
            }
        }
    """
    teacher_assignments = teacher_assignments or {}

    checks = {
        "flag_ceremony": check_flag_ceremony(schedule),
        "weekly_frequency": check_weekly_frequency(
            schedule, sections, required_overrides, section_requirements
        ),
        "teacher_daily_load": check_teacher_daily_load(
            schedule,
            teacher_assignments,
            max_teacher_periods_per_day,
            section_teacher=section_teacher,
            teacher_max_weekly=teacher_max_weekly,
        ),
        "double_booking": check_double_booking(
            schedule, teacher_assignments, section_teacher=section_teacher
        ),
        "section_conflicts": check_section_conflicts(schedule),
    }

    all_violations = [v for vs in checks.values() for v in vs]

    return {
        "valid": len(all_violations) == 0,
        "violation_count": len(all_violations),
        "violations": all_violations,
        "checks": checks,
    }
