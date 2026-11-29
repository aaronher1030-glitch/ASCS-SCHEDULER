"""
saas_backend/app/services/seeder_curriculum.py

Generates a complete, schedulable dataset for a grade level from the MATATAG
curriculum template.

Grades 9 and 10 come from the school's official timetable
(``seeder_bsanhs``). The school's official records for Grades 7 and 8 were not
part of the supplied dataset, so this module builds them from DepEd Order
010/012, s. 2024 (MATATAG) core learning areas plus the program (division)
subjects, and sizes the teacher roster so every subject has enough qualified
teachers at the DepEd 30-period weekly load.

Everything is deterministic: the same grade always produces the same sections,
teachers, rooms and subjects, so evaluation trials differ only by solver seed.
"""
from __future__ import annotations

import math
from typing import Any

from sqlalchemy.orm import Session

from app.models.entities import Faculty, Room, Section, Subject
from app.services.curriculum import MAX_PERIODS_PER_WEEK, curriculum_for

# Sections per program for a template grade (3 STE + 4 TVE + the rest Regular).
_TEMPLATE_PROGRAM_PLAN = [("STE", 3), ("TVE", 4), ("Regular", 23)]

# Room types required by the specialized subjects.
_ROOM_TYPES = ["home_room", "science_lab", "computer_lab", "tle_workshop", "arts_room", "gym"]

_TEACHER_WEEKLY_CAP = 30  # DO 005 s.2024


def seed_curriculum_grade(
    db: Session,
    tenant_id: str,
    grade_level: str,
    sections_count: int = 30,
) -> dict[str, Any]:
    """
    Seed one grade level from the MATATAG curriculum template.

    Returns a summary dict (counts + the subject frequencies used).
    """
    if sections_count < 1:
        raise ValueError("sections_count must be >= 1.")

    # ── Sections ──────────────────────────────────────────────────────────────
    plan: list[tuple[str, int]] = []
    remaining = sections_count
    for program, count in _TEMPLATE_PROGRAM_PLAN:
        if remaining <= 0:
            break
        take = min(count, remaining)
        plan.append((program, take))
        remaining -= take
    if remaining > 0:
        plan.append(("Regular", remaining))

    sections: list[Section] = []
    index = 0
    for program, count in plan:
        for _ in range(count):
            index += 1
            sections.append(
                Section(
                    name=f"{grade_level.replace(' ', '')}-{program}-{index:02d}",
                    grade_level=grade_level,
                    program=program,
                    specialization=program,
                    adviser=None,
                    enrollment=45,
                    tenant_id=tenant_id,
                )
            )
            db.add(sections[-1])
    db.flush()

    # ── Subjects ──────────────────────────────────────────────────────────────
    programs_present = sorted({program for program, _ in plan})
    subjects: dict[tuple[str, str | None], Subject] = {}
    for program in programs_present:
        for item in curriculum_for(grade_level, program):
            key = (item.title, item.program)
            if key in subjects:
                continue
            subjects[key] = Subject(
                code=item.code,
                title=item.title,
                units=1,
                year_level=grade_level,
                required_hours_per_week=item.freq,
                subject_type=item.subject_type,
                program=item.program,
                tenant_id=tenant_id,
            )
            db.add(subjects[key])
    db.flush()

    # ── Rooms ─────────────────────────────────────────────────────────────────
    rooms: list[Room] = []
    for room_index in range(1, len(sections) + 1):
        room = Room(
            room_number=f"{grade_level.replace(' ', '')}-R{room_index:02d}",
            capacity=45,
            floor=1,
            is_available=True,
            room_type="home_room",
            tenant_id=tenant_id,
        )
        db.add(room)
        rooms.append(room)
    db.flush()
    for section, room in zip(sections, rooms):
        section.room_id = room.id

    for room_type in _ROOM_TYPES[1:]:
        db.add(
            Room(
                room_number=f"{grade_level.replace(' ', '')}-{room_type}",
                capacity=45,
                floor=1,
                is_available=True,
                room_type=room_type,
                tenant_id=tenant_id,
            )
        )
    db.flush()

    # ── Teachers sized to the actual demand ───────────────────────────────────
    sections_by_program: dict[str, int] = {}
    for section in sections:
        sections_by_program[section.program] = sections_by_program.get(section.program, 0) + 1

    teacher_count = 0
    frequencies: dict[str, int] = {}
    for (title, program), subject in sorted(subjects.items(), key=lambda kv: kv[0][0]):
        frequencies.setdefault(title, subject.required_hours_per_week)
        demand_sections = sections_by_program.get(program, 0) if program else len(sections)
        demand = subject.required_hours_per_week * demand_sections
        needed = max(1, math.ceil(demand / _TEACHER_WEEKLY_CAP))
        for teacher_index in range(1, needed + 1):
            db.add(
                Faculty(
                    name=f"{grade_level} {title} Teacher {teacher_index}",
                    department=title,
                    employment_type="Full-time",
                    binary_availability_mask=[True] * 40,
                    subject_specializations=[title],
                    max_weekly_periods=_TEACHER_WEEKLY_CAP,
                    tenant_id=tenant_id,
                )
            )
            teacher_count += 1
    db.commit()

    total_periods = sum(frequencies[title] for title in frequencies)
    return {
        "tenant_id": tenant_id,
        "grade_level": grade_level,
        "sections_count": len(sections),
        "subjects_count": len(subjects),
        "faculty_count": teacher_count,
        "rooms_count": len(rooms) + len(_ROOM_TYPES) - 1,
        "subject_frequencies": frequencies,
        "periods_per_section": total_periods,
        "within_slot_budget": total_periods <= MAX_PERIODS_PER_WEEK,
        "programs": programs_present,
    }
