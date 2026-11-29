"""
saas_backend/app/services/teacher_allocator.py

Teacher-to-class allocation.

The CP-SAT timetable model needs to know *who* teaches each (section, subject)
pair; otherwise a generated schedule cannot answer "what is Teacher X's load?"
or "is Teacher X available at that slot?", which are two of the paper's
parameters.

Allocation is solved separately from timetabling, exactly as schools do it:
first distribute the teaching load, then build the timetable. The allocator is
deterministic (sorted inputs, no randomness) so every evaluation trial starts
from the same allocation and only the CP-SAT seed varies.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field


@dataclass
class TeacherSpec:
    name: str
    specializations: list[str] = field(default_factory=list)
    max_weekly_periods: int = 30
    availability: list[bool] | None = None


@dataclass
class SectionSpec:
    id: int
    name: str
    grade_level: str = "Grade 7"
    program: str = "Regular"
    specialization: str | None = None
    adviser: str | None = None
    home_room_id: int | None = None


@dataclass
class SubjectSpec:
    title: str
    freq: int
    subject_type: str = "core"
    program: str | None = None
    code: str | None = None
    grade_level: str | None = None


@dataclass
class AllocationResult:
    assignments: dict[tuple[int, str], str] = field(default_factory=dict)
    loads: dict[str, int] = field(default_factory=dict)
    # [{section_id, subject, reason}]
    unallocated: list[dict] = field(default_factory=list)
    # [{teacher, load, max_weekly_periods}]
    overloaded: list[dict] = field(default_factory=list)
    # Non-fatal notes (e.g. advisory fallback for Homeroom Guidance).
    warnings: list[str] = field(default_factory=list)

    def teacher_for(self, section_id: int, subject: str) -> str | None:
        return self.assignments.get((section_id, subject))


def _norm(value: str) -> str:
    return " ".join(value.lower().replace("-", " ").replace("_", " ").split())


# Philippine subject-code <-> full-title aliases, so a teacher registered with
# "AP" matches a subject stored as "Araling Panlipunan" and vice versa.
_SUBJECT_ALIASES: dict[str, list[str]] = {
    "ap": ["araling panlipunan", "social studies"],
    "esp": ["edukasyon sa pagpapakatao", "values ed", "values education"],
    "tve": ["technical vocational education", "tle", "technology and livelihood education"],
    "mapeh": ["music arts pe health", "music arts physical education health"],
    "eng": ["english"],
    "fil": ["filipino"],
    "math": ["mathematics"],
    "sci": ["science"],
    "hgp": ["homeroom guidance", "homeroom guidance program", "rhgp"],
    "rhgp": ["homeroom guidance", "homeroom guidance program", "hgp"],
    "entrep": ["entrepreneurship"],
    "res1": ["research i", "research 1"],
    "res2": ["research ii", "research 2"],
    "elec": ["electronics"],
}


def _expand_keys(keys: set[str]) -> set[str]:
    """Expand a set of normalised subject names with their known aliases."""
    expanded = set(keys)
    for key in list(keys):
        for code, aliases in _SUBJECT_ALIASES.items():
            code_key = _norm(code)
            alias_keys = {_norm(alias) for alias in aliases}
            if key == code_key or key in alias_keys:
                expanded.add(code_key)
                expanded |= alias_keys
    return expanded


def _teacher_can_teach(teacher: TeacherSpec, subject: SubjectSpec) -> bool:
    if not teacher.specializations:
        return True  # generic teacher — eligible everywhere (flagged by caller)
    subject_keys = {_norm(subject.title)}
    if subject.code:
        subject_keys.add(_norm(subject.code))
    subject_keys = _expand_keys(subject_keys)
    for spec in teacher.specializations:
        spec_key = _norm(spec)
        if not spec_key:
            continue
        for key in _expand_keys({spec_key}):
            for candidate in subject_keys:
                if key == candidate or key in candidate or candidate in key:
                    return True
    return False


def _teacher_has_capacity(teacher: TeacherSpec) -> bool:
    if teacher.availability is None:
        return True
    return any(teacher.availability)


def allocate_teachers(
    sections: list[SectionSpec],
    subjects: list[SubjectSpec],
    teachers: list[TeacherSpec],
    subject_program_map: dict[str, str | None] | None = None,
) -> AllocationResult:
    """
    Assign one teacher to every required (section, subject) pair.

    A pair is only created when the subject applies to the section's program
    (core subjects apply to all programs; specialised subjects only to their
    own program). Subjects are processed rarest-first so specialist teachers
    are not consumed by generic assignments.
    """
    result = AllocationResult()
    if not teachers:
        for section in sections:
            for subject in subjects:
                if not _applies(subject, section, subject_program_map):
                    continue
                result.unallocated.append(
                    {
                        "section_id": section.id,
                        "subject": subject.title,
                        "reason": "No teachers configured.",
                    }
                )
        return result

    teachers = sorted(teachers, key=lambda t: t.name)
    for teacher in teachers:
        result.loads[teacher.name] = 0

    # Build the demand list: (section, subject, eligible teachers).
    demand: list[tuple[int, str, list[TeacherSpec]]] = []
    for section in sections:
        for subject in subjects:
            if not _applies(subject, section, subject_program_map):
                continue
            eligible = [
                t for t in teachers
                if _teacher_can_teach(t, subject) and _teacher_has_capacity(t)
            ]
            demand.append((section.id, subject.title, eligible))

    # Rarest subject first (fewest eligible teachers), then section id.
    demand.sort(key=lambda item: (len(item[2]), item[1], item[0]))

    freq_by_title = {subject.title: subject.freq for subject in subjects}

    for section_id, subject_title, eligible in demand:
        freq = freq_by_title.get(subject_title, 1)
        if not eligible:
            # Fallback 1: the section adviser teaches Homeroom Guidance / advisory
            # subjects in Philippine public schools.
            section = next((s for s in sections if s.id == section_id), None)
            adviser = (section.adviser or "").strip() if section else ""
            adviser_teacher = next((t for t in teachers if t.name == adviser), None)
            if adviser_teacher is not None:
                result.assignments[(section_id, subject_title)] = adviser_teacher.name
                result.loads[adviser_teacher.name] += freq
                result.warnings.append(
                    f"Section {section_id}/{subject_title}: no subject specialist; "
                    f"assigned to adviser {adviser_teacher.name}."
                )
                continue

            # Fallback 2: least-loaded teacher, so the subject is never silently
            # dropped from the timetable.
            under_cap_all = [
                t for t in teachers
                if result.loads[t.name] + freq <= t.max_weekly_periods
            ]
            chosen = min(under_cap_all or teachers, key=lambda t: (result.loads[t.name], t.name))
            result.assignments[(section_id, subject_title)] = chosen.name
            result.loads[chosen.name] += freq
            result.warnings.append(
                f"Section {section_id}/{subject_title}: no qualified teacher; "
                f"assigned to least-loaded teacher {chosen.name}."
            )
            if result.loads[chosen.name] > chosen.max_weekly_periods:
                result.overloaded.append(
                    {
                        "teacher": chosen.name,
                        "load": result.loads[chosen.name],
                        "max_weekly_periods": chosen.max_weekly_periods,
                    }
                )
            continue

        # Least-loaded qualified teacher; deterministic tie-break by name.
        under_cap = [
            t for t in eligible
            if result.loads[t.name] + freq <= t.max_weekly_periods
        ]
        pool = under_cap or eligible
        chosen = min(pool, key=lambda t: (result.loads[t.name], t.name))

        result.assignments[(section_id, subject_title)] = chosen.name
        result.loads[chosen.name] += freq

        if result.loads[chosen.name] > chosen.max_weekly_periods:
            result.overloaded.append(
                {
                    "teacher": chosen.name,
                    "load": result.loads[chosen.name],
                    "max_weekly_periods": chosen.max_weekly_periods,
                }
            )

    # De-duplicate overloaded entries (a teacher can cross the cap once).
    seen: set[str] = set()
    unique_overloaded = []
    for item in result.overloaded:
        if item["teacher"] in seen:
            continue
        seen.add(item["teacher"])
        unique_overloaded.append(item)
    result.overloaded = unique_overloaded

    return result


def _applies(
    subject: SubjectSpec,
    section: SectionSpec,
    subject_program_map: dict[str, str | None] | None,
) -> bool:
    if subject.grade_level is not None and _norm(subject.grade_level) != _norm(section.grade_level):
        return False
    program = subject.program
    if subject_program_map is not None:
        program = subject_program_map.get(subject.title, program)
    if program is None:
        return True
    return _norm(program) == _norm(section.program)


def summarize_allocation(allocation: AllocationResult) -> dict:
    """Compact, JSON-safe summary used by build artifacts and the evaluator."""
    loads = sorted(allocation.loads.items(), key=lambda kv: (-kv[1], kv[0]))
    return {
        "assigned_pairs": len(allocation.assignments),
        "teachers_used": sum(1 for _, load in loads if load > 0),
        "loads": [{"teacher": name, "weekly_periods": load} for name, load in loads],
        "unallocated": allocation.unallocated,
        "overloaded": allocation.overloaded,
        "warnings": allocation.warnings,
    }
