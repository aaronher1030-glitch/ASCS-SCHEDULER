"""
saas_backend/app/api/routes_reports.py

Report generation endpoints:
  GET /api/v1/reports/sf7           → eSF7 Excel download
  GET /api/v1/reports/teacher-load  → Teacher load summary JSON
"""
from __future__ import annotations

import io
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.core.auth import require_roles, require_tenant_access
from app.db.database import get_db
from app.models.entities import Faculty, ScheduleEntry, Subject, User
from app.services.sf7_exporter import (
    SF7SchoolInfo, build_sf7_data, export_sf7_excel
)

router = APIRouter(prefix="/api/v1/reports", tags=["Reports"])


@router.get("/sf7")
def download_sf7(
    _: User = Depends(require_roles("admin", "scheduler", "registrar", "viewer")),
    tenant_id: str = Depends(require_tenant_access),
    school_year: str = Query(default="2024-2025"),
    school_name: str = Query(default="Benigno S. Aquino National High School"),
    school_id: str = Query(default="300378"),
    region: str = Query(default="Region III"),
    division: str = Query(default="Tarlac Province"),
    district: str = Query(default="Tarlac City"),
    db: Session = Depends(get_db),
) -> Response:
    """
    Generate and download a DepEd SF-7 Excel file for the given tenant/school year.
    """
    # Fetch finalized schedule entries
    entries = (
        db.query(ScheduleEntry)
        .filter(
            ScheduleEntry.tenant_id == tenant_id,
            ScheduleEntry.status == "finalized",
        )
        .all()
    )

    if not entries:
        raise HTTPException(
            status_code=404,
            detail=f"No finalized schedule entries found for tenant '{tenant_id}'.",
        )

    # Build schedule tuples
    schedule: list[tuple[int, str, int, int]] = []
    subject_code_map: dict[int, str] = {}

    for entry in entries:
        subj = db.query(Subject).filter(Subject.id == entry.subject_id).first()
        code = subj.code if subj else f"SUBJ{entry.subject_id}"
        subject_code_map[entry.subject_id] = code
        # Use section_name as a hash for section_id (string → int)
        section_id = abs(hash(entry.section_name)) % 10000
        schedule.append((section_id, code, entry.day_of_week, entry.time_slot))

    # Fetch faculty
    faculty_list = (
        db.query(Faculty)
        .filter(Faculty.tenant_id == tenant_id)
        .all()
    )

    faculty_records = [
        {
            "name": f.name,
            "plantilla_position": getattr(f, "plantilla_position", None) or "Teacher I",
            "degree_major": getattr(f, "degree_major", None) or "",
            "advisory_section": getattr(f, "advisory_section", None) or "",
            "fund_source": "National",
            "sex": "",
            "tin": "",
        }
        for f in faculty_list
    ]

    # Build teacher_assignments from entries
    teacher_assignments: dict[str, list[str]] = {}
    for entry in entries:
        if entry.faculty_id is None:
            continue
        faculty = next((f for f in faculty_list if f.id == entry.faculty_id), None)
        if faculty:
            subj_code = subject_code_map.get(entry.subject_id, "UNKNOWN")
            teacher_assignments.setdefault(faculty.name, [])
            if subj_code not in teacher_assignments[faculty.name]:
                teacher_assignments[faculty.name].append(subj_code)

    school_info = SF7SchoolInfo(
        school_name=school_name,
        school_id=school_id,
        region=region,
        division=division,
        district=district,
        school_year=school_year,
    )

    sf7_data = build_sf7_data(
        school_info=school_info,
        schedule=schedule,
        teacher_assignments=teacher_assignments,
        faculty_records=faculty_records,
    )

    try:
        excel_bytes = export_sf7_excel(sf7_data)
    except ImportError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    filename = f"SF7_{tenant_id}_{school_year.replace('-', '_')}.xlsx"
    return Response(
        content=excel_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/teacher-load")
def get_teacher_load(
    _: User = Depends(require_roles("admin", "scheduler", "registrar", "viewer")),
    tenant_id: str = Depends(require_tenant_access),
    db: Session = Depends(get_db),
) -> dict:
    """
    Return a summary of teaching load per faculty member (periods per day).
    """
    entries = (
        db.query(ScheduleEntry)
        .filter(ScheduleEntry.tenant_id == tenant_id)
        .all()
    )

    faculty_list = (
        db.query(Faculty)
        .filter(Faculty.tenant_id == tenant_id)
        .all()
    )
    faculty_map = {f.id: f.name for f in faculty_list}

    day_names = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]
    load_summary: dict[str, dict] = {}

    for entry in entries:
        if entry.faculty_id is None:
            continue
        teacher_name = faculty_map.get(entry.faculty_id, f"Faculty#{entry.faculty_id}")
        if teacher_name not in load_summary:
            load_summary[teacher_name] = {
                "total_periods": 0,
                "daily_periods": {d: 0 for d in day_names},
                "is_overloaded": False,
            }
        day_name = day_names[entry.day_of_week] if entry.day_of_week < 5 else "Unknown"
        load_summary[teacher_name]["total_periods"] += 1
        load_summary[teacher_name]["daily_periods"][day_name] += 1
        if load_summary[teacher_name]["daily_periods"][day_name] > 6:
            load_summary[teacher_name]["is_overloaded"] = True

    return {"tenant_id": tenant_id, "teacher_load": load_summary}
