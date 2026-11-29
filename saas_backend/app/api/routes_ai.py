"""
saas_backend/app/api/routes_ai.py

AI assistant + AI interpretation endpoints.

`POST /ai/chat`      — conversational assistant (Gemini when configured).
`POST /ai/interpret` — converts a free-text scheduling request into validated
                       scheduling parameters for the CP-SAT engine.

Both endpoints fall back to deterministic rule-based logic when no
``GEMINI_API_KEY`` is configured, so the product never depends on a paid API to
demonstrate the paper's "AI-assisted interpretation" claim.
"""

import os
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.auth import require_roles, require_tenant_access
from app.db.database import get_db
from app.models.entities import ConflictLog, Faculty, ScheduleEntry, Subject, User
from app.services.ai_interpreter import interpret_schedule_request

router = APIRouter()
_gemini_model = None


def _get_gemini_model():
    global _gemini_model
    api_key = os.getenv("GEMINI_API_KEY")
    if _gemini_model is None and api_key:
        try:
            import google.generativeai as genai

            genai.configure(api_key=api_key)
            _gemini_model = genai.GenerativeModel(
                model_name="gemini-1.5-flash",
                system_instruction=(
                    "You are an expert AI assistant for an Automated Class Scheduling System "
                    "used in a Philippine K-12 school. You help administrators optimise "
                    "timetables, resolve scheduling conflicts, suggest faculty assignments, "
                    "and answer questions about the schedule. Be concise, practical, and "
                    "always use school-appropriate language."
                ),
            )
        except Exception:  # noqa: BLE001
            _gemini_model = None
    return _gemini_model


# ── Pydantic schemas ──────────────────────────────────────────────────────────
class ChatRequest(BaseModel):
    message: str
    tenant_id: str = "default-tenant"


class ChatResponse(BaseModel):
    reply: str
    used_ai: bool = False


class InterpretRequest(BaseModel):
    request: str = Field(min_length=1, max_length=2000)
    grade_levels: list[str] = Field(default_factory=list)
    programs: list[str] = Field(default_factory=list)
    tenant_id: str = "default-tenant"


class InterpretResponse(BaseModel):
    grade_levels: list[str]
    programs: list[str]
    constraints: dict[str, bool]
    preferences: list[str]
    days_per_week: Optional[int] = None
    periods_per_day: Optional[int] = None
    lunch_period: Optional[int] = None
    used_ai: bool = False
    model: str = "rule-based"
    interpretation_notes: list[str] = Field(default_factory=list)


# ── Context builder ───────────────────────────────────────────────────────────
def _build_context(db: Session, tenant_id: str) -> str:
    """Fetch live DB context to inject into the AI prompt."""
    try:
        faculty_count = db.query(Faculty).filter(Faculty.tenant_id == tenant_id).count()
        subject_count = db.query(Subject).filter(Subject.tenant_id == tenant_id).count()
        scheduled_count = (
            db.query(ScheduleEntry)
            .filter(ScheduleEntry.tenant_id == tenant_id, ScheduleEntry.status == "finalized")
            .count()
        )
        pending_count = (
            db.query(ScheduleEntry)
            .filter(ScheduleEntry.tenant_id == tenant_id, ScheduleEntry.status == "pending")
            .count()
        )
        unassigned_count = (
            db.query(ScheduleEntry)
            .filter(ScheduleEntry.tenant_id == tenant_id, ScheduleEntry.faculty_id.is_(None))
            .count()
        )
        conflict_count = (
            db.query(ConflictLog)
            .filter(ConflictLog.tenant_id == tenant_id, ConflictLog.is_resolved.is_(False))
            .count()
        )

        return (
            f"Current schedule context for tenant '{tenant_id}':\n"
            f"- Faculty members: {faculty_count}\n"
            f"- Subjects configured: {subject_count}\n"
            f"- Finalized schedule entries: {scheduled_count}\n"
            f"- Pending schedule entries: {pending_count}\n"
            f"- Entries without assigned faculty: {unassigned_count}\n"
            f"- Unresolved conflicts: {conflict_count}\n"
        )
    except Exception:  # noqa: BLE001
        return "Context unavailable (database not seeded yet).\n"


# ── Fallback rule-based responses ─────────────────────────────────────────────
def _fallback_response(message: str) -> str:
    msg_lower = message.lower()
    if any(kw in msg_lower for kw in ["unassigned", "suggestion", "suggest", "recommend"]):
        return (
            "**Unassigned subjects**\n\n"
            "Some subjects could not be placed. To get AI-powered suggestions, set the "
            "**GEMINI_API_KEY** environment variable.\n\n"
            "**Quick tips**\n"
            "- Check the Dashboard for the unassigned-subject count\n"
            "- Use Manual Override to place them manually\n"
            "- Ensure faculty members have subject specialisations in the Faculty Manager"
        )
    if any(kw in msg_lower for kw in ["conflict", "scan", "error", "double"]):
        return (
            "**Conflict scan**\n\n"
            "The Conflict Monitor runs automatically after schedule generation.\n\n"
            "**Common conflicts**\n"
            "- Room double-booking (same room, same period, different sections)\n"
            "- Teacher double-booking\n"
            "- Teacher availability violations\n"
            "- Lunch-period violations"
        )
    if any(kw in msg_lower for kw in ["help", "what can you", "how"]):
        return (
            "**I'm the AquiSched AI Assistant.**\n\n"
            "I can help with:\n"
            "- Unassigned subjects\n"
            "- Conflict detection\n"
            "- Faculty load\n"
            "- Schedule optimisation tips\n\n"
            "_Set GEMINI_API_KEY for full AI capabilities._"
        )
    return (
        f'I understand you asked: **"{message}"**\n\n'
        "I'm running in deterministic demo mode. For AI-generated answers, configure "
        "the `GEMINI_API_KEY` environment variable.\n\n"
        "Try asking about:\n- Unassigned subjects\n- Schedule conflicts\n- Faculty load balancing"
    )


# ── Routes ────────────────────────────────────────────────────────────────────
@router.post("/chat", response_model=ChatResponse)
def ai_chat(
    request: ChatRequest,
    _: User = Depends(require_roles("admin", "scheduler", "registrar", "viewer")),
    tenant_id: str = Depends(require_tenant_access),
    db: Session = Depends(get_db),
):
    if request.tenant_id != tenant_id:
        raise HTTPException(status_code=403, detail="Tenant mismatch in payload")
    model = _get_gemini_model()
    if model:
        try:
            context = _build_context(db, request.tenant_id)
            full_prompt = f"{context}\n\nUser question: {request.message}"
            response = model.generate_content(full_prompt)
            return ChatResponse(reply=response.text, used_ai=True)
        except Exception as exc:  # noqa: BLE001
            return ChatResponse(
                reply=(
                    f"AI temporarily unavailable: {str(exc)[:100]}\n\n"
                    + _fallback_response(request.message)
                ),
                used_ai=False,
            )
    return ChatResponse(reply=_fallback_response(request.message), used_ai=False)


@router.post("/interpret", response_model=InterpretResponse)
def interpret_request(
    payload: InterpretRequest,
    _: User = Depends(require_roles("admin", "scheduler", "registrar", "viewer")),
    tenant_id: str = Depends(require_tenant_access),
) -> InterpretResponse:
    """
    Convert a free-text scheduling request into scheduling parameters.

    Example: "Build the Grade 9 STE and Grade 10 regular schedules, keep lunch
    free and avoid back-to-back Math and Science."
    """
    if payload.tenant_id != tenant_id:
        raise HTTPException(status_code=403, detail="Tenant mismatch in payload")
    result: dict[str, Any] = interpret_schedule_request(
        payload.request,
        {
            "grade_levels": payload.grade_levels,
            "programs": payload.programs,
        },
    )
    return InterpretResponse(**result)
