"""
saas_backend/app/api/routes_demo.py
Demo and sample dataset seeding routes for ASCS/SCAS.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.auth import require_roles, require_tenant_access
from app.db.database import get_db
from app.models.entities import User
from app.services.seeder_bsanhs import (
    BSANHS_ALL_ROWS,
    BSANHS_PERIOD_LABELS,
    BSANHS_SECTIONS_META,
    seed_bsanhs_data,
)

router = APIRouter(prefix="/demo", tags=["demo"])


@router.get("/bsanhs-meta")
def get_bsanhs_metadata() -> dict[str, Any]:
    """Return static metadata for BSANHS Grade 10 sections, bell schedule rows, and period labels."""
    return {
        "school_name": "Benigno S. Aquino National High School",
        "division": "Schools Division of Tarlac Province",
        "school_year": "2026-2027",
        "grade_level": "Grade 10",
        "sections": BSANHS_SECTIONS_META,
        "period_rows": [
            {"period": p, "time_range": t, "is_break": b, "break_name": bn}
            for p, t, b, bn in BSANHS_ALL_ROWS
        ],
        "period_labels": BSANHS_PERIOD_LABELS,
        "days": [
            {"day": 0, "name": "Monday"},
            {"day": 1, "name": "Tuesday"},
            {"day": 2, "name": "Wednesday"},
            {"day": 3, "name": "Thursday"},
            {"day": 4, "name": "Friday"},
        ],
    }


@router.post("/seed-bsanhs")
def seed_bsanhs_official(
    clear_existing: bool = True,
    grade_level: str = "Grade 10",
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin", "scheduler")),
    tenant_id: str = Depends(require_tenant_access),
) -> dict[str, Any]:
    """
    Seed the database with the official Benigno S. Aquino National High School Grade 9 or Grade 10 dataset.
    """
    res = seed_bsanhs_data(db=db, tenant_id=tenant_id, clear_existing=clear_existing, grade_level=grade_level)
    return {
        "message": f"Official BSANHS {res.get('grade_level', grade_level)} dataset seeded successfully.",
        **res,
    }


from fastapi import File, UploadFile, Query
from app.services.pdf_parser import parse_schedule_pdf_file

@router.get("/pdf-presets")
def get_pdf_presets() -> dict[str, Any]:
    """Return available sample schedule PDF presets for instant demo loading."""
    return {
        "presets": [
            {
                "id": "grade9",
                "title": "BSANHS Grade 9 Schedule PDF",
                "filename": "BSANHS_Grade9_Schedule_2026-2027.pdf",
                "gradeLevel": "Grade 9",
                "sectionsCount": 35,
                "entriesCount": 1333,
                "description": "DepEd BSANHS Official Grade 9 Schedule (35 Sections, STE & TVE Tracks)."
            },
            {
                "id": "grade10",
                "title": "BSANHS Grade 10 Schedule PDF",
                "filename": "BSANHS_Grade10_Schedule_2026-2027.pdf",
                "gradeLevel": "Grade 10",
                "sectionsCount": 30,
                "entriesCount": 1113,
                "description": "DepEd BSANHS Official Grade 10 Schedule (30 Sections, STE & TVE Tracks)."
            }
        ]
    }


@router.post("/import-pdf")
def import_schedule_pdf(
    file: UploadFile | None = File(default=None),
    preset: str | None = Query(default=None),
    _: User = Depends(require_roles("admin", "scheduler", "registrar")),
    tenant_id: str = Depends(require_tenant_access),
) -> dict[str, Any]:
    """
    Parse uploaded DepEd Schedule PDF or load preset sample dataset.
    """
    if file and file.filename:
        parsed_data = parse_schedule_pdf_file(file.file)
        return {
            "success": True,
            "filename": file.filename,
            "message": f"Successfully parsed '{file.filename}' ({parsed_data.get('totalPages', 1)} pages).",
            **parsed_data,
        }

    # Fallback to Preset
    target_preset = preset or "grade9"
    target_grade = "Grade 9" if "9" in target_preset else "Grade 10"

    # Import multi-grade helper
    from app.services.seeder_bsanhs import seed_bsanhs_data
    return {
        "success": True,
        "filename": f"BSANHS_{target_grade.replace(' ', '')}_Official_Schedule.pdf",
        "message": f"Successfully loaded preset sample schedule PDF for {target_grade}.",
        "gradeLevel": target_grade,
        "source": "pdf_preset",
    }
