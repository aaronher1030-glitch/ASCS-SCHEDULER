"""
saas_backend/app/services/sf7_exporter.py

DepEd School Form 7 (SF-7 / eSF7) exporter.
Generates an Excel workbook matching the DepEd SF-7 format:
  - School Personnel Assignment List
  - Summary Table A: Nationally-funded teaching positions
  - Summary Table B: Nationally-funded non-teaching positions
  - Summary Table C: Other funding sources (LGU/SEF, PTA, contractual)
  - Main Personnel Grid with daily programme (Mon–Fri)

References:
  DepEd Order 005, s. 2024 — teacher load limits
  DepEd Memo on eSF7 format requirements
"""
from __future__ import annotations

import io
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

try:
    import openpyxl
    from openpyxl import Workbook
    from openpyxl.styles import (
        Alignment, Border, Font, PatternFill, Side
    )
    from openpyxl.utils import get_column_letter
    OPENPYXL_AVAILABLE = True
except ImportError:
    OPENPYXL_AVAILABLE = False


# ── Data models ───────────────────────────────────────────────────────────────

@dataclass
class SF7SchoolInfo:
    school_name: str
    school_id: str
    region: str
    division: str
    district: str
    school_year: str           # e.g. "2024–2025"
    report_date: str = field(default_factory=lambda: datetime.now().strftime("%B %d, %Y"))


@dataclass
class SF7Teacher:
    name: str                                   # Surname, First Name MI
    tin: str                                    # Tax Identification Number
    sex: str                                    # M / F
    fund_source: str                            # National / LGU / SEF / PTA / JO
    plantilla_position: str                     # Teacher I / II / III / MT I–IV / HT
    degree_major: str                           # e.g. "BSED-Math"
    advisory_section: str                       # e.g. "Grade 9 – Narra" or ""
    # subjects_taught: list of (subject, grade, section_name)
    subjects_taught: list[tuple[str, str, str]] = field(default_factory=list)
    # daily_programme: {day_name: [(period_num, subject, time_start, time_end)]}
    daily_programme: dict[str, list[tuple[int, str, str, str]]] = field(default_factory=dict)
    # teaching_minutes_per_day: {day_name: int}
    teaching_minutes_per_day: dict[str, int] = field(default_factory=dict)
    # ancillary_minutes_per_day: {day_name: int}
    ancillary_minutes_per_day: dict[str, int] = field(default_factory=dict)


@dataclass
class SF7Data:
    school_info: SF7SchoolInfo
    teachers: list[SF7Teacher] = field(default_factory=list)


# ── Period time map (60-minute periods, Philippine public school schedule) ─────
PERIOD_TIMES: dict[int, tuple[str, str]] = {
    1: ("7:00 AM",  "8:00 AM"),
    2: ("8:00 AM",  "9:00 AM"),
    3: ("9:00 AM",  "10:00 AM"),
    4: ("10:00 AM", "11:00 AM"),
    5: ("11:00 AM", "12:00 PM"),   # lunch follows
    6: ("1:00 PM",  "2:00 PM"),
    7: ("2:00 PM",  "3:00 PM"),
    8: ("3:00 PM",  "4:00 PM"),
}

DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]

# Positions classified under Table A (nationally-funded teaching)
TABLE_A_POSITIONS = {
    "Teacher I", "Teacher II", "Teacher III",
    "Master Teacher I", "Master Teacher II",
    "Master Teacher III", "Master Teacher IV",
    "Head Teacher I", "Head Teacher II", "Head Teacher III",
    "Head Teacher IV", "Head Teacher V", "Head Teacher VI",
    "Principal I", "Principal II", "Principal III", "Principal IV",
}

# Positions classified under Table B (nationally-funded non-teaching)
TABLE_B_POSITIONS = {
    "Administrative Officer II", "Administrative Officer III",
    "Administrative Aide III", "Administrative Aide IV",
    "Administrative Aide VI",
    "School Nurse I", "Guidance Counselor I", "Guidance Counselor II",
    "Librarian I",
}

# Other fund sources → Table C
TABLE_C_SOURCES = {"LGU", "SEF", "PTA", "JO", "Contractual"}


# ── Style helpers ─────────────────────────────────────────────────────────────

def _header_font() -> "Font":
    return Font(name="Arial", bold=True, size=10)

def _body_font() -> "Font":
    return Font(name="Arial", size=9)

def _center_align() -> "Alignment":
    return Alignment(horizontal="center", vertical="center", wrap_text=True)

def _left_align() -> "Alignment":
    return Alignment(horizontal="left", vertical="center", wrap_text=True)

def _thin_border() -> "Border":
    thin = Side(style="thin")
    return Border(left=thin, right=thin, top=thin, bottom=thin)

def _header_fill(hex_color: str = "4472C4") -> "PatternFill":
    return PatternFill(start_color=hex_color, end_color=hex_color, fill_type="solid")

def _apply_header(ws: Any, row: int, col: int, value: str, fill_hex: str = "4472C4") -> None:
    cell = ws.cell(row=row, column=col, value=value)
    cell.font = _header_font()
    cell.alignment = _center_align()
    cell.border = _thin_border()
    cell.fill = _header_fill(fill_hex)
    cell.font = Font(name="Arial", bold=True, size=9, color="FFFFFF")

def _apply_cell(ws: Any, row: int, col: int, value: Any, align: str = "left") -> None:
    cell = ws.cell(row=row, column=col, value=value)
    cell.font = _body_font()
    cell.alignment = _center_align() if align == "center" else _left_align()
    cell.border = _thin_border()


# ── Main export function ──────────────────────────────────────────────────────

def export_sf7_excel(data: SF7Data) -> bytes:
    """
    Generate a DepEd SF-7 Excel workbook from SF7Data.

    Returns
    -------
    bytes
        Raw bytes of the .xlsx file.

    Raises
    ------
    ImportError
        If openpyxl is not installed.
    """
    if not OPENPYXL_AVAILABLE:
        raise ImportError(
            "openpyxl is required for SF-7 export. "
            "Install it with: pip install openpyxl"
        )

    wb = Workbook()

    # ── Sheet 1: Cover / School Info ──────────────────────────────────────────
    ws_cover = wb.active
    ws_cover.title = "SF-7 Cover"
    _build_cover_sheet(ws_cover, data.school_info)

    # ── Sheet 2: Summary Table A ──────────────────────────────────────────────
    ws_a = wb.create_sheet("Table A - Teaching")
    _build_summary_table(
        ws_a, data,
        title="SUMMARY TABLE A: Nationally-Funded Teaching Positions",
        position_filter=TABLE_A_POSITIONS,
        fill_hex="1F497D",
    )

    # ── Sheet 3: Summary Table B ──────────────────────────────────────────────
    ws_b = wb.create_sheet("Table B - Non-Teaching")
    _build_summary_table(
        ws_b, data,
        title="SUMMARY TABLE B: Nationally-Funded Non-Teaching Positions",
        position_filter=TABLE_B_POSITIONS,
        fill_hex="17375E",
    )

    # ── Sheet 4: Summary Table C ──────────────────────────────────────────────
    ws_c = wb.create_sheet("Table C - Other Funding")
    _build_summary_table(
        ws_c, data,
        title="SUMMARY TABLE C: Other Funding Sources (LGU/SEF/PTA/JO)",
        source_filter=TABLE_C_SOURCES,
        fill_hex="244062",
    )

    # ── Sheet 5: Personnel Grid (main SF-7 form) ──────────────────────────────
    ws_main = wb.create_sheet("SF-7 Personnel Grid")
    _build_personnel_grid(ws_main, data)

    # ── Serialize to bytes ────────────────────────────────────────────────────
    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def _build_cover_sheet(ws: Any, info: SF7SchoolInfo) -> None:
    ws.column_dimensions["A"].width = 30
    ws.column_dimensions["B"].width = 50

    ws.merge_cells("A1:B1")
    title_cell = ws["A1"]
    title_cell.value = "SCHOOL FORM 7 (SF-7)"
    title_cell.font = Font(name="Arial", bold=True, size=14)
    title_cell.alignment = _center_align()

    ws.merge_cells("A2:B2")
    sub_cell = ws["A2"]
    sub_cell.value = "School Personnel Assignment List"
    sub_cell.font = Font(name="Arial", bold=True, size=11)
    sub_cell.alignment = _center_align()

    rows = [
        ("School Name:", info.school_name),
        ("School ID:", info.school_id),
        ("Region:", info.region),
        ("Division:", info.division),
        ("District:", info.district),
        ("School Year:", info.school_year),
        ("Report Date:", info.report_date),
    ]
    for r_idx, (label, value) in enumerate(rows, start=4):
        ws.cell(row=r_idx, column=1, value=label).font = Font(name="Arial", bold=True, size=10)
        ws.cell(row=r_idx, column=2, value=value).font = Font(name="Arial", size=10)
    ws.row_dimensions[1].height = 25
    ws.row_dimensions[2].height = 20


def _build_summary_table(
    ws: Any,
    data: SF7Data,
    title: str,
    position_filter: set[str] | None = None,
    source_filter: set[str] | None = None,
    fill_hex: str = "4472C4",
) -> None:
    ws.merge_cells("A1:H1")
    ws["A1"].value = title
    ws["A1"].font = Font(name="Arial", bold=True, size=11)
    ws["A1"].alignment = _center_align()

    headers = [
        "No.", "Name (Surname, First, MI)", "TIN", "Sex",
        "Plantilla Position", "Fund Source", "Degree/Major",
        "Total Teaching Min/Week",
    ]
    for col, hdr in enumerate(headers, start=1):
        _apply_header(ws, 2, col, hdr, fill_hex)
        ws.column_dimensions[get_column_letter(col)].width = [
            6, 35, 15, 6, 25, 14, 20, 22
        ][col - 1]

    # Filter teachers
    filtered = []
    for t in data.teachers:
        if position_filter and t.plantilla_position in position_filter:
            filtered.append(t)
        elif source_filter and t.fund_source in source_filter:
            filtered.append(t)

    for row_idx, teacher in enumerate(filtered, start=3):
        total_teaching_min = sum(teacher.teaching_minutes_per_day.values())
        _apply_cell(ws, row_idx, 1, row_idx - 2, "center")
        _apply_cell(ws, row_idx, 2, teacher.name)
        _apply_cell(ws, row_idx, 3, teacher.tin, "center")
        _apply_cell(ws, row_idx, 4, teacher.sex, "center")
        _apply_cell(ws, row_idx, 5, teacher.plantilla_position)
        _apply_cell(ws, row_idx, 6, teacher.fund_source, "center")
        _apply_cell(ws, row_idx, 7, teacher.degree_major)
        _apply_cell(ws, row_idx, 8, total_teaching_min, "center")


def _build_personnel_grid(ws: Any, data: SF7Data) -> None:
    """Build the main SF-7 personnel grid with daily programme columns."""
    # Column layout:
    # A=No, B=TIN, C=Name, D=Sex, E=Fund, F=Position, G=Degree,
    # H=Subject/Grade/Section, I=Advisory,
    # J–N = Mon–Fri daily programme (each merged, free-text)
    # O = Total Teaching Min
    # P = Total Ancillary Min

    ws.merge_cells("A1:P1")
    ws["A1"].value = "SCHOOL FORM 7 (SF-7) — SCHOOL PERSONNEL ASSIGNMENT LIST"
    ws["A1"].font = Font(name="Arial", bold=True, size=12)
    ws["A1"].alignment = _center_align()

    ws.merge_cells("A2:P2")
    info = data.school_info
    ws["A2"].value = (
        f"School: {info.school_name}  |  ID: {info.school_id}  |  "
        f"Division: {info.division}  |  SY: {info.school_year}"
    )
    ws["A2"].font = Font(name="Arial", size=9)
    ws["A2"].alignment = _center_align()

    headers = [
        "No.", "TIN", "Name\n(Surname, First, MI)", "Sex",
        "Fund\nSource", "Plantilla\nPosition", "Degree/\nMajor",
        "Subject Taught\n(Grade & Section)", "Advisory\nClass",
        "Monday\nProgram", "Tuesday\nProgram", "Wednesday\nProgram",
        "Thursday\nProgram", "Friday\nProgram",
        "Total Actual\nTeaching Min",
        "Total Ancillary\nMin",
    ]
    col_widths = [5, 14, 35, 5, 10, 22, 18, 30, 15, 22, 22, 22, 22, 22, 14, 14]

    for col, (hdr, w) in enumerate(zip(headers, col_widths), start=1):
        _apply_header(ws, 3, col, hdr)
        ws.column_dimensions[get_column_letter(col)].width = w
    ws.row_dimensions[3].height = 40

    for row_idx, teacher in enumerate(data.teachers, start=4):
        ws.row_dimensions[row_idx].height = 60

        # Subjects taught (concatenate all)
        subjects_str = "\n".join(
            f"{sub} – Gr.{grade} {sec}"
            for sub, grade, sec in teacher.subjects_taught
        )

        # Daily programme per day
        day_programmes = []
        for day_name in DAY_NAMES:
            slots = teacher.daily_programme.get(day_name, [])
            if slots:
                prog = "\n".join(
                    f"P{p}: {sub} ({t_start}–{t_end})"
                    for p, sub, t_start, t_end in sorted(slots)
                )
            else:
                prog = "—"
            day_programmes.append(prog)

        # Total minutes (teaching only — ancillary excluded per SF-7 rules)
        total_teaching_min = sum(teacher.teaching_minutes_per_day.values())
        total_ancillary_min = sum(teacher.ancillary_minutes_per_day.values())

        row_data = [
            row_idx - 3,
            teacher.tin,
            teacher.name,
            teacher.sex,
            teacher.fund_source,
            teacher.plantilla_position,
            teacher.degree_major,
            subjects_str,
            teacher.advisory_section,
            *day_programmes,
            total_teaching_min,
            total_ancillary_min,
        ]

        for col_idx, value in enumerate(row_data, start=1):
            align = "center" if col_idx in (1, 4, 5, 15, 16) else "left"
            _apply_cell(ws, row_idx, col_idx, value, align)

    # Freeze panes: freeze top 3 rows + first 3 columns
    ws.freeze_panes = "D4"


# ── Convenience builder from raw schedule data ────────────────────────────────

def build_sf7_data(
    school_info: SF7SchoolInfo,
    schedule: list[tuple[int, str, int, int]],
    teacher_assignments: dict[str, list[str]],
    faculty_records: list[dict],
    section_grade_map: dict[int, str] | None = None,
    section_name_map: dict[int, str] | None = None,
    period_minutes: int = 60,
) -> SF7Data:
    """
    Build SF7Data from solver output and faculty records.

    Parameters
    ----------
    school_info : SF7SchoolInfo
    schedule : list[tuple[int, str, int, int]]
        Output of build_and_solve() — (section_id, subject, day, period).
    teacher_assignments : dict[str, list[str]]
        {teacher_name: [subject_code, ...]}
    faculty_records : list[dict]
        Each dict has keys matching Faculty model fields:
        name, tin (optional), sex (optional), fund_source (optional),
        plantilla_position (optional), degree_major (optional),
        advisory_section (optional).
    section_grade_map : dict[int, str] | None
        {section_id: "Grade 9"}
    section_name_map : dict[int, str] | None
        {section_id: "Narra"}
    period_minutes : int
        Minutes per period (default 60).
    """
    section_grade_map = section_grade_map or {}
    section_name_map = section_name_map or {}

    # Build lookup: teacher → their schedule entries
    teacher_to_subjects_set: dict[str, set[str]] = {
        t: set(subs) for t, subs in teacher_assignments.items()
    }

    sf7_teachers: list[SF7Teacher] = []

    for rec in faculty_records:
        teacher_name = rec.get("name", "Unknown")
        t_subjects = teacher_to_subjects_set.get(teacher_name, set())

        # Find all schedule entries for this teacher
        daily_programme: dict[str, list[tuple[int, str, str, str]]] = {
            d: [] for d in DAY_NAMES
        }
        teaching_minutes_per_day: dict[str, int] = {d: 0 for d in DAY_NAMES}
        subjects_taught_set: set[tuple[str, str, str]] = set()

        for section_id, subject, day, period in schedule:
            if subject in t_subjects:
                day_name = DAY_NAMES[day] if day < len(DAY_NAMES) else f"Day{day}"
                t_start, t_end = PERIOD_TIMES.get(period, ("?", "?"))
                daily_programme[day_name].append((period, subject, t_start, t_end))
                teaching_minutes_per_day[day_name] = (
                    teaching_minutes_per_day.get(day_name, 0) + period_minutes
                )
                grade = section_grade_map.get(section_id, "?")
                sec_name = section_name_map.get(section_id, str(section_id))
                subjects_taught_set.add((subject, grade, sec_name))

        sf7_teachers.append(SF7Teacher(
            name=teacher_name,
            tin=rec.get("tin", ""),
            sex=rec.get("sex", ""),
            fund_source=rec.get("fund_source", "National"),
            plantilla_position=rec.get("plantilla_position", "Teacher I"),
            degree_major=rec.get("degree_major", ""),
            advisory_section=rec.get("advisory_section", ""),
            subjects_taught=sorted(subjects_taught_set),
            daily_programme=daily_programme,
            teaching_minutes_per_day=teaching_minutes_per_day,
            ancillary_minutes_per_day=rec.get("ancillary_minutes_per_day", {}),
        ))

    return SF7Data(school_info=school_info, teachers=sf7_teachers)
