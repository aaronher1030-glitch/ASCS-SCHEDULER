from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.auth import require_roles, require_tenant_access
from app.db.database import get_db
from app.models.entities import Section, User
from app.schemas.sections import (
    VALID_GRADE_LEVELS,
    VALID_PROGRAMS,
    SectionCreateRequest,
    SectionResponse,
    SectionUpdateRequest,
)

router = APIRouter(prefix="/sections", tags=["sections"])


def _get_or_404(section_id: int, tenant_id: str, db: Session) -> Section:
    row = (
        db.query(Section)
        .filter(Section.id == section_id, Section.tenant_id == tenant_id)
        .first()
    )
    if not row:
        raise HTTPException(status_code=404, detail="Section not found.")
    return row


def _validate(grade_level: str | None, program: str | None) -> None:
    if grade_level and grade_level not in VALID_GRADE_LEVELS:
        raise HTTPException(
            status_code=422,
            detail=f"Invalid grade_level '{grade_level}'. Expected one of {VALID_GRADE_LEVELS}.",
        )
    if program and program not in VALID_PROGRAMS:
        raise HTTPException(
            status_code=422,
            detail=f"Invalid program '{program}'. Expected one of {VALID_PROGRAMS}.",
        )


@router.get("", response_model=list[SectionResponse])
def list_sections(
    grade_level: str | None = Query(default=None),
    program: str | None = Query(default=None),
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin", "scheduler", "registrar", "viewer")),
    tenant_id: str = Depends(require_tenant_access),
) -> list[SectionResponse]:
    q = db.query(Section).filter(Section.tenant_id == tenant_id)
    if grade_level:
        q = q.filter(Section.grade_level == grade_level)
    if program:
        q = q.filter(Section.program == program)
    rows = q.order_by(Section.grade_level, Section.name).all()
    return [SectionResponse.model_validate(r) for r in rows]


@router.post("", response_model=SectionResponse, status_code=201)
def create_section(
    payload: SectionCreateRequest,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin", "registrar", "scheduler")),
    tenant_id: str = Depends(require_tenant_access),
) -> SectionResponse:
    if payload.tenant_id != tenant_id:
        raise HTTPException(status_code=403, detail="Tenant mismatch in payload.")
    _validate(payload.grade_level, payload.program)
    row = Section(**payload.model_dump())
    db.add(row)
    db.commit()
    db.refresh(row)
    return SectionResponse.model_validate(row)


@router.patch("/{section_id}", response_model=SectionResponse)
def update_section(
    section_id: int,
    payload: SectionUpdateRequest,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin", "registrar", "scheduler")),
    tenant_id: str = Depends(require_tenant_access),
) -> SectionResponse:
    row = _get_or_404(section_id, tenant_id, db)
    data = payload.model_dump(exclude_unset=True)
    _validate(data.get("grade_level"), data.get("program"))
    for field, value in data.items():
        setattr(row, field, value)
    db.commit()
    db.refresh(row)
    return SectionResponse.model_validate(row)


@router.delete("/{section_id}", status_code=204)
def delete_section(
    section_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin", "registrar")),
    tenant_id: str = Depends(require_tenant_access),
) -> None:
    row = _get_or_404(section_id, tenant_id, db)
    db.delete(row)
    db.commit()
