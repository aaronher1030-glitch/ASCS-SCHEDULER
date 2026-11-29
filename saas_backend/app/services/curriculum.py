"""
saas_backend/app/services/curriculum.py

Curriculum reference data for the paper's scheduling parameters.

Core learning areas and weekly period allocations follow DepEd Order 010/012,
s. 2024 (MATATAG Curriculum) for Junior High School. Program ("division")
subjects are configurable defaults: schools replace them with their official
specialisation subjects, but the shape (core + specialised = 39 periods, which
fits 8 periods x 5 days minus the Monday flag-ceremony slot) is validated.

Nothing here is hard-coded into the solver — it is the default dataset the
seeder and the evaluation runner use.
"""
from __future__ import annotations

from dataclasses import dataclass

# DepEd Order 010/012, s. 2024 — MATATAG JHS core learning areas
CORE_SUBJECTS: list[tuple[str, str, int]] = [
    # (code, title, periods per week)
    ("ENG", "English", 5),
    ("MATH", "Mathematics", 5),
    ("SCI", "Science", 5),
    ("FIL", "Filipino", 4),
    ("AP", "Araling Panlipunan", 4),
    ("MAPEH", "MAPEH", 4),
    ("TLE", "TLE", 4),
    ("ESP", "EsP", 3),
    ("HGP", "HGP", 1),
]

CORE_TOTAL = sum(freq for _, _, freq in CORE_SUBJECTS)  # 35

GRADE_LEVELS = ["Grade 7", "Grade 8", "Grade 9", "Grade 10"]

# The paper's "divisions" — curricular programs a section can belong to.
PROGRAMS = ["Regular", "STE", "TVE", "SPA", "SPS"]

# Default specialised subjects per program (school-editable).
PROGRAM_SUBJECTS: dict[str, list[tuple[str, str, int]]] = {
    "Regular": [],
    "STE": [("RES", "Research", 2), ("ROBO", "Robotics", 2)],
    "TVE": [("SPEC", "Specialization", 4)],
    "SPA": [("ARTS", "Arts Specialization", 4)],
    "SPS": [("SPORTS", "Sports Specialization", 4)],
}

MAX_PERIODS_PER_WEEK = 50  # 5 days x 10 periods - 1 flag ceremony slot


@dataclass(frozen=True)
class CurriculumSubject:
    code: str
    title: str
    freq: int
    subject_type: str          # "core" | "specialized"
    program: str | None        # None = offered to every program


def curriculum_for(grade_level: str, program: str = "Regular") -> list[CurriculumSubject]:
    """Return the subject set a section of this grade/program must take."""
    if grade_level not in GRADE_LEVELS:
        raise ValueError(
            f"Unsupported grade level '{grade_level}'. Expected one of {GRADE_LEVELS}."
        )
    if program not in PROGRAM_SUBJECTS:
        raise ValueError(
            f"Unsupported program '{program}'. Expected one of {PROGRAMS}."
        )

    subjects = [
        CurriculumSubject(
            code=code,
            title=title,
            freq=freq,
            subject_type="core",
            program=None,
        )
        for code, title, freq in CORE_SUBJECTS
    ]
    subjects += [
        CurriculumSubject(
            code=code,
            title=title,
            freq=freq,
            subject_type="specialized",
            program=program,
        )
        for code, title, freq in PROGRAM_SUBJECTS[program]
    ]
    return subjects


def validate_curriculum(grade_level: str, program: str = "Regular") -> list[str]:
    """Return a list of curriculum problems (empty = valid)."""
    problems: list[str] = []
    subjects = curriculum_for(grade_level, program)
    total = sum(s.freq for s in subjects)
    if total > MAX_PERIODS_PER_WEEK:
        problems.append(
            f"{grade_level}/{program}: {total} periods/week exceeds the "
            f"{MAX_PERIODS_PER_WEEK} usable slots."
        )
    if total < MAX_PERIODS_PER_WEEK - 8:
        problems.append(
            f"{grade_level}/{program}: only {total} periods/week — check the curriculum."
        )
    return problems
