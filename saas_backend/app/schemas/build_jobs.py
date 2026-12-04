from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class BuildStatus(str, Enum):
    queued = "queued"
    running = "running"
    failed = "failed"
    succeeded = "succeeded"
    published = "published"


class SectionInput(BaseModel):
    id: int
    name: str
    grade_level: str = "Grade 7"
    # The paper's "division": curricular program/track of the section.
    program: str = "Regular"
    # School-specific track/trade inside the program (e.g. "FOOD TECHNOLOGY").
    specialization: str | None = None
    home_room_id: int | None = None


class SubjectInput(BaseModel):
    name: str
    freq: int = Field(ge=1, le=10)
    subject_type: str = "core"          # core | specialized
    program: str | None = None          # None = offered to every program


class TeacherInput(BaseModel):
    name: str
    subjects: list[str] = Field(default_factory=list)
    # 40-element (5 days x 8 periods) availability mask; True = available.
    availability: list[bool] | None = Field(default=None, min_length=40, max_length=40)
    max_weekly_periods: int = Field(default=30, ge=1, le=60)


class ConstraintProfileInput(BaseModel):
    no_consec_major: bool = True
    protect_lunch: bool = True
    lunch_period: int = Field(default=5, ge=1, le=12)
    prevent_teacher_double_booking: bool = True
    unique_rooms: bool = True


class BuildJobCreateRequest(BaseModel):
    tenant_id: str
    school_id: str
    school_name: str
    school_year: str
    terms_per_year: int = Field(default=3, ge=1, le=4)
    program: str = Field(default="JHS")
    grade_level: str | None = None
    days_per_week: int = Field(default=5, ge=3, le=6)
    periods_per_day: int = Field(default=9, ge=1, le=12)
    max_rooms: int = Field(default=35, ge=1, le=500)
    sections: list[SectionInput]
    subjects: list[SubjectInput]
    teachers: list[TeacherInput] = Field(default_factory=list)
    constraints: ConstraintProfileInput = Field(default_factory=ConstraintProfileInput)
    # Optional free-text request interpreted by the AI component.
    natural_language_request: str | None = None
    # Solver seed (one per evaluation trial).
    seed: int | None = None


class BuildConflict(BaseModel):
    code: str
    message: str
    severity: str = "warning"
    suggested_action: str | None = None


class ScheduledClass(BaseModel):
    section_id: int
    subject: str
    day: int
    period: int
    room: int | None = None
    teacher: str | None = None


class BuildArtifact(BaseModel):
    total_classes: int
    solve_seconds: float
    peak_memory_mb: float | None = None
    status_label: str = "OPTIMAL"
    scheduled_classes: list[ScheduledClass]
    conflicts: list[BuildConflict] = Field(default_factory=list)
    unassigned: list[dict[str, Any]] = Field(default_factory=list)
    metrics: dict[str, Any] = Field(default_factory=dict)
    allocation: dict[str, Any] = Field(default_factory=dict)
    ai_interpretation: dict[str, Any] | None = None


class BuildJobResponse(BaseModel):
    job_id: str
    status: BuildStatus
    created_at: datetime
    updated_at: datetime
    progress: int = 0
    error: str | None = None
    artifact: BuildArtifact | None = None
