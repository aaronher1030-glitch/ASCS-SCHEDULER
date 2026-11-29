"""
saas_backend/app/services/seeder_bsanhs.py

Seeds the official BSANHS Grade 9 or Grade 10 schedule dataset into the database
for a tenant.

The seeder derives every scheduling parameter from the official timetable rather
than inventing values:

* weekly lesson frequency per subject  = max periods that subject occupies in
  any single section (this is the real curriculum load, e.g. 5 for English,
  7 for TVE);
* sections                             = one row per official section, with the
  section's specialization recorded as its ``program`` (the paper's
  "division");
* core vs specialized subjects         = TVE / Entrepreneurship / Research /
  Electronics are specialized, everything else is core;
* teacher specializations              = the teacher's official subject list;
* room types                           = taken from the room catalog.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

from sqlalchemy.orm import Session

from app.models.entities import Faculty, Room, ScheduleEntry, Section, Subject

from app.data.sample_schedule_bsanhs import (
    BSANHS_ALL_ROWS,
    BSANHS_PERIOD_LABELS,
    BSANHS_SECTIONS_META,
    BSANHS_SECTIONS_META as G10_SECTIONS_META,
    BSANHS_TEACHERS_RAW as G10_TEACHERS_RAW,
    BSANHS_ROOMS_DB as G10_ROOMS_DB,
    BSANHS_PENDING_SCHEDULE as G10_PENDING_SCHEDULE,
    BSANHS_PENDING_TEACHERS as G10_PENDING_TEACHERS,
    BSANHS_PENDING_ROOMS as G10_PENDING_ROOMS,
)
from app.data.sample_schedule_bsanhs_g9 import (
    BSANHS_G9_SECTIONS_META as G9_SECTIONS_META,
    BSANHS_G9_TEACHERS_RAW as G9_TEACHERS_RAW,
    BSANHS_G9_ROOMS_DB as G9_ROOMS_DB,
    BSANHS_G9_SCHEDULE_ENTRIES as G9_SCHEDULE_ENTRIES,
)

__all__ = [
    "BSANHS_ALL_ROWS",
    "BSANHS_PERIOD_LABELS",
    "BSANHS_SECTIONS_META",
    "SUBJECT_TITLE_MAP",
    "seed_bsanhs_data",
    "seed_bsanhs_all_grades",
]


SUBJECT_TITLE_MAP = {
    "AP": ("AP", "Araling Panlipunan"),
    "English": ("ENG", "English"),
    "Filipino": ("FIL", "Filipino"),
    "Mathematics": ("MATH", "Mathematics"),
    "Science": ("SCI", "Science"),
    "MAPEH": ("MAPEH", "MAPEH"),
    "TVE": ("TVE", "TVE"),
    "Values Ed.": ("ESP", "Edukasyon sa Pagpapakatao"),
    "VALUES ED.": ("ESP", "Edukasyon sa Pagpapakatao"),
    "Electronics": ("ELEC", "Electronics"),
    "Entrepreneurship": ("ENTREP", "Entrepreneurship"),
    "Research I": ("RES1", "Research I"),
    "Research II": ("RES2", "Research II"),
    "RHGP": ("HGP", "Homeroom Guidance"),
}

# Subjects that are the section's specialization rather than a core learning area.
SPECIALIZED_SUBJECTS = {
    "TVE",
    "Electronics",
    "Entrepreneurship",
    "Research I",
    "Research II",
}

# Which curricular program (the paper's "division") a specialized subject serves.
SUBJECT_PROGRAM = {
    "TVE": "TVE",
    "Entrepreneurship": "TVE",
    "Research I": "STE",
    "Research II": "STE",
    "Electronics": "STE",
}


def _program_of(specialization: str) -> str:
    """Map a school specialization/trade to the curricular program (division)."""
    return "STE" if str(specialization).strip().upper() == "STE" else "TVE"

# Room catalog type -> internal room type understood by the solver.
_ROOM_TYPE_MAP = {
    "lecture room": "home_room",
    "home room": "home_room",
    "classroom": "home_room",
    "science lab": "science_lab",
    "science laboratory": "science_lab",
    "computer lab": "computer_lab",
    "computer laboratory": "computer_lab",
    "tle workshop": "tle_workshop",
    "shop": "tle_workshop",
    "gym": "gym",
    "gymnasium": "gym",
    "arts room": "arts_room",
}


def _room_type(raw: Any) -> str:
    return _ROOM_TYPE_MAP.get(str(raw or "").strip().lower(), "home_room")


def _subject_frequencies(
    rows: list[tuple[int, str, int, int]],
) -> tuple[dict[str, int], dict[str, str]]:
    """
    Weekly frequency = the most common number of periods a subject occupies in
    a single section (the curriculum load). The mode is used instead of the max
    so a single over-loaded section cannot inflate the requirement for the
    whole grade; ties fall back to the larger value.

    Returns ``(frequencies, canonical_names)`` where ``canonical_names`` maps an
    upper-cased raw subject name to its canonical spelling (so "Values Ed." and
    "VALUES ED." become one subject).
    """
    per_section: Counter[tuple[int, str]] = Counter()
    canonical: dict[str, str] = {}
    for section_id, subject, _day, _period in rows:
        if not subject:
            continue
        key = subject.strip().upper()
        canonical.setdefault(key, subject.strip())
        per_section[(section_id, key)] += 1

    by_subject: dict[str, list[int]] = defaultdict(list)
    for (_section_id, key), count in per_section.items():
        by_subject[key].append(count)

    frequencies: dict[str, int] = {}
    for key, counts in by_subject.items():
        counts.sort()
        ranked = Counter(counts).most_common()
        best = max(ranked, key=lambda item: (item[1], item[0]))[0]
        frequencies[canonical[key]] = max(1, best)
    return frequencies, canonical


def seed_bsanhs_data(
    db: Session,
    tenant_id: str,
    clear_existing: bool = True,
    grade_level: str = "Grade 10",
) -> dict[str, Any]:
    """
    Populate the database with the complete official BSANHS Grade 9 or Grade 10
    dataset for a given tenant.
    """
    is_g9 = grade_level.strip().lower() in ("grade 9", "g9", "9")
    target_grade = "Grade 9" if is_g9 else "Grade 10"

    sections_meta = G9_SECTIONS_META if is_g9 else G10_SECTIONS_META
    teachers_raw = G9_TEACHERS_RAW if is_g9 else G10_TEACHERS_RAW
    rooms_db = G9_ROOMS_DB if is_g9 else G10_ROOMS_DB

    if clear_existing:
        db.query(ScheduleEntry).filter(ScheduleEntry.tenant_id == tenant_id).delete()
        db.query(Section).filter(Section.tenant_id == tenant_id).delete()
        db.query(Faculty).filter(Faculty.tenant_id == tenant_id).delete()
        db.query(Room).filter(Room.tenant_id == tenant_id).delete()
        db.query(Subject).filter(Subject.tenant_id == tenant_id).delete()
        db.flush()

    # When adding a second grade, reuse the existing catalog instead of
    # duplicating faculty, rooms and subjects.
    existing_faculty: dict[str, Faculty] = {
        row.name: row
        for row in db.query(Faculty).filter(Faculty.tenant_id == tenant_id).all()
    }
    existing_rooms: dict[str, Room] = {
        str(row.room_number).strip().upper(): row
        for row in db.query(Room).filter(Room.tenant_id == tenant_id).all()
    }
    existing_subjects: dict[tuple[str, str], Subject] = {
        (row.title, row.year_level): row
        for row in db.query(Subject).filter(Subject.tenant_id == tenant_id).all()
    }

    # ── Normalise the timetable into (section_id, subject, day, period) ───────
    entry_teacher: dict[tuple[int, str, int, int], str | None] = {}
    entry_room: dict[tuple[int, str, int, int], str | None] = {}

    if is_g9:
        rows: list[tuple[int, str, int, int]] = []
        for sec_id, sub_name, day, per, teacher_name, room_name in G9_SCHEDULE_ENTRIES:
            key = (sec_id, sub_name, day, per)
            rows.append((sec_id, sub_name, day, per))
            entry_teacher[key] = teacher_name
            entry_room[key] = room_name
    else:
        rows = [
            (sec_id, sub_name, day, per)
            for sec_id, sub_name, day, per in G10_PENDING_SCHEDULE
        ]
        for sec_id, sub_name, day, per in rows:
            key = (sec_id, sub_name, day, per)
            entry_teacher[key] = G10_PENDING_TEACHERS.get((sec_id, sub_name))
            entry_room[key] = G10_PENDING_ROOMS.get((sec_id, sub_name))

    frequencies, canonical_names = _subject_frequencies(rows)
    unique_sub_names = sorted(frequencies)

    # ── Subjects ──────────────────────────────────────────────────────────────
    subject_map: dict[str, Subject] = {}
    for sub_name in unique_sub_names:
        code_prefix, title = SUBJECT_TITLE_MAP.get(
            sub_name, (sub_name[:10].upper(), sub_name)
        )
        existing = existing_subjects.get((title, target_grade))
        if existing is not None:
            subject_map[sub_name] = existing
            continue
        subject_map[sub_name] = Subject(
            code=f"{code_prefix}_{target_grade.replace(' ', '')}",
            title=title,
            units=1,
            year_level=target_grade,
            required_hours_per_week=frequencies[sub_name],
            subject_type="specialized" if sub_name.upper() in {s.upper() for s in SPECIALIZED_SUBJECTS} else "core",
            program=SUBJECT_PROGRAM.get(sub_name),
            tenant_id=tenant_id,
        )
        db.add(subject_map[sub_name])
    db.flush()

    # ── Rooms ─────────────────────────────────────────────────────────────────
    room_map: dict[str, Room] = dict(existing_rooms)
    for room in rooms_db:
        key = str(room["name"]).strip().upper()
        if key in room_map:
            continue
        room_obj = Room(
            room_number=room["name"],
            capacity=room.get("capacity", 45),
            floor=1,
            is_available=True,
            room_type=_room_type(room.get("type")),
            tenant_id=tenant_id,
        )
        db.add(room_obj)
        room_map[key] = room_obj
    db.flush()

    # ── Sections (the paper's "divisions" live here) ──────────────────────────
    section_map: dict[int, Section] = {}
    section_names: dict[int, str] = {}
    for meta in sections_meta:
        section_id = meta["id"]
        room = room_map.get(str(meta.get("room", "")).strip().upper())
        specialization = str(meta.get("specialization") or "Regular").strip() or "Regular"
        section = Section(
            name=meta["name"],
            grade_level=target_grade,
            program=_program_of(specialization),
            specialization=specialization,
            adviser=meta.get("adviser"),
            room_id=room.id if room else None,
            enrollment=45,
            tenant_id=tenant_id,
        )
        db.add(section)
        section_map[section_id] = section
        section_names[section_id] = meta["name"]
    db.flush()

    # ── Faculty ───────────────────────────────────────────────────────────────
    faculty_map: dict[str, Faculty] = dict(existing_faculty)
    for teacher in teachers_raw:
        name = teacher["name"].strip()
        if name in faculty_map:
            continue
        specializations = []
        for raw_subject in teacher.get("subjects") or []:
            _code, title = SUBJECT_TITLE_MAP.get(raw_subject, (raw_subject, raw_subject))
            if title not in specializations:
                specializations.append(title)
        faculty_map[name] = Faculty(
            name=name,
            department=teacher.get("dept", "General"),
            employment_type="Full-time",
            binary_availability_mask=[True] * 40,
            subject_specializations=specializations,
            max_weekly_periods=30,
            tenant_id=tenant_id,
        )
        db.add(faculty_map[name])
    db.flush()

    # ── Schedule entries ──────────────────────────────────────────────────────
    job_id = f"job_bsanhs_{target_grade.lower().replace(' ', '')}_demo"
    entries_count = 0

    for section_id, sub_name, day, period in rows:
        canonical = canonical_names.get(sub_name.strip().upper(), sub_name)
        subject = subject_map.get(canonical)
        if not subject:
            continue

        key = (section_id, sub_name, day, period)
        teacher_name = entry_teacher.get(key)
        room_name = entry_room.get(key)

        faculty = faculty_map.get(str(teacher_name).strip()) if teacher_name else None
        room = room_map.get(str(room_name).strip().upper()) if room_name else None

        db.add(
            ScheduleEntry(
                subject_id=subject.id,
                faculty_id=faculty.id if faculty else None,
                room_id=room.id if room else None,
                section_name=section_names.get(section_id, f"Section {section_id}"),
                day_of_week=day,
                time_slot=period,
                status="finalized",
                job_id=job_id,
                tenant_id=tenant_id,
            )
        )
        entries_count += 1

    db.commit()

    return {
        "tenant_id": tenant_id,
        "grade_level": target_grade,
        "sections_count": len(section_map),
        "subjects_count": len(subject_map),
        "faculty_count": len(faculty_map),
        "rooms_count": len(room_map),
        "schedule_entries_count": entries_count,
        "subject_frequencies": frequencies,
        "school_name": "Benigno S. Aquino National High School",
        "school_year": "2026-2027",
    }


def seed_bsanhs_all_grades(
    db: Session,
    tenant_id: str,
    grades: tuple[str, ...] = ("Grade 9", "Grade 10"),
) -> dict[str, Any]:
    """
    Seed several grade levels for one tenant (the evaluation dataset).

    The first grade resets the tenant catalog; later grades merge into it so
    shared faculty, rooms and subjects are not duplicated.
    """
    results: list[dict[str, Any]] = []
    for index, grade in enumerate(grades):
        results.append(
            seed_bsanhs_data(
                db,
                tenant_id,
                clear_existing=index == 0,
                grade_level=grade,
            )
        )
    db.commit()
    return {
        "tenant_id": tenant_id,
        "grades": [result["grade_level"] for result in results],
        "sections_count": sum(result["sections_count"] for result in results),
        "subjects_count": sum(result["subjects_count"] for result in results),
        "faculty_count": max((result["faculty_count"] for result in results), default=0),
        "rooms_count": max((result["rooms_count"] for result in results), default=0),
        "schedule_entries_count": sum(
            result["schedule_entries_count"] for result in results
        ),
        "per_grade": results,
    }
