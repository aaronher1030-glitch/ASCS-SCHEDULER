from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

VALID_GRADE_LEVELS = ["Grade 7", "Grade 8", "Grade 9", "Grade 10", "Grade 11", "Grade 12"]
VALID_PROGRAMS = ["Regular", "STE", "TVE", "SPA", "SPS"]


class SectionBase(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    grade_level: str = Field(default="Grade 7", max_length=20)
    program: str = Field(default="Regular", max_length=40)
    specialization: str | None = Field(default=None, max_length=100)
    adviser: str | None = Field(default=None, max_length=150)
    room_id: int | None = None
    enrollment: int = Field(default=40, ge=1, le=100)


class SectionCreateRequest(SectionBase):
    tenant_id: str = Field(default="default-tenant", max_length=120)


class SectionUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    grade_level: str | None = Field(default=None, max_length=20)
    program: str | None = Field(default=None, max_length=40)
    specialization: str | None = Field(default=None, max_length=100)
    adviser: str | None = Field(default=None, max_length=150)
    room_id: int | None = None
    enrollment: int | None = Field(default=None, ge=1, le=100)


class SectionResponse(SectionBase):
    id: int
    tenant_id: str
    created_at: datetime

    model_config = {"from_attributes": True}
