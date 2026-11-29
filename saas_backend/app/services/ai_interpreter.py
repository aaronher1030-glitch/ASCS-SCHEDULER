"""
saas_backend/app/services/ai_interpreter.py

AI-assisted interpretation of a free-text scheduling request.

The paper claims the AI component "assists in interpreting scheduling inputs and
identifying user-defined preferences". This module implements exactly that,
and nothing more: the AI never invents sections, teachers or subjects and never
places a class. It converts a natural-language request into validated scheduling
parameters, which the deterministic CP-SAT engine then solves.

If ``GEMINI_API_KEY`` is set the request goes to Gemini; otherwise a
deterministic rule-based parser produces the same shape of output. Both paths
return an audit trail (``used_ai``, ``model``, ``interpretation_notes``), so an
evaluation trial is reproducible even without an API key.
"""
from __future__ import annotations

import json
import os
import re
from typing import Any

from app.services.curriculum import GRADE_LEVELS, PROGRAMS

ALLOWED_CONSTRAINTS = (
    "no_consec_major",
    "protect_lunch",
    "prevent_teacher_double_booking",
    "unique_rooms",
)

_PROGRAM_ALIASES = {
    "ste": "STE",
    "science technology engineering": "STE",
    "science, technology": "STE",
    "tve": "TVE",
    "technical vocational": "TVE",
    "tech voc": "TVE",
    "spa": "SPA",
    "arts": "SPA",
    "sps": "SPS",
    "sports": "SPS",
    "regular": "Regular",
}


def _rule_based(text: str, context: dict[str, Any]) -> dict[str, Any]:
    lowered = text.lower()

    grades = sorted(
        {
            f"Grade {m}"
            for m in re.findall(r"\bgrade\s*(7|8|9|10)\b", lowered)
        }
        | {
            f"Grade {m}"
            for m in re.findall(r"\bg(7|8|9|10)\b", lowered)
        }
    )
    if not grades:
        grades = list(context.get("grade_levels") or [])

    programs: list[str] = []
    for alias, program in _PROGRAM_ALIASES.items():
        if alias in lowered and program not in programs:
            programs.append(program)
    if not programs:
        programs = list(context.get("programs") or [])

    constraints = {
        "no_consec_major": True,
        "protect_lunch": True,
        "prevent_teacher_double_booking": True,
        "unique_rooms": True,
    }
    if any(k in lowered for k in ("no back-to-back", "back to back", "consecutive major")):
        constraints["no_consec_major"] = True
    if any(k in lowered for k in ("ignore lunch", "do not protect lunch", "no lunch protection")):
        constraints["protect_lunch"] = False
    if any(k in lowered for k in ("ignore availability", "ignore teacher availability")):
        constraints["prevent_teacher_double_booking"] = False

    periods = re.search(r"\b(\d{1,2})\s*(?:periods?|slots?)\s*(?:per|a)\s*day\b", lowered)
    days = re.search(r"\b(\d)\s*days?\s*(?:per|a)\s*week\b", lowered)
    lunch = re.search(r"lunch\s*(?:is|at|on)?\s*(?:period\s*)?(\d{1,2})", lowered)

    preferences: list[str] = []
    if "morning" in lowered:
        preferences.append("Prefer morning slots for major subjects.")
    if "afternoon" in lowered:
        preferences.append("Prefer afternoon slots for minor subjects.")
    if "balance" in lowered or "balanced" in lowered:
        preferences.append("Balance weekly teaching load across teachers.")
    if "compact" in lowered or "fewer gaps" in lowered:
        preferences.append("Minimise idle gaps in teacher schedules.")

    return {
        "grade_levels": [g for g in grades if g in GRADE_LEVELS],
        "programs": [p for p in programs if p in PROGRAMS],
        "constraints": constraints,
        "preferences": preferences,
        "days_per_week": int(days.group(1)) if days else None,
        "periods_per_day": int(periods.group(1)) if periods else None,
        "lunch_period": int(lunch.group(1)) if lunch else None,
        "used_ai": False,
        "model": "rule-based",
        "interpretation_notes": [
            "Parsed with the deterministic fallback parser (no GEMINI_API_KEY).",
        ],
    }


def _validate(parsed: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
    grades = [g for g in parsed.get("grade_levels", []) if g in GRADE_LEVELS]
    programs = [p for p in parsed.get("programs", []) if p in PROGRAMS]
    constraints = {
        key: bool(parsed.get("constraints", {}).get(key, True))
        for key in ALLOWED_CONSTRAINTS
    }
    preferences = [str(p) for p in parsed.get("preferences", []) if str(p).strip()][:10]

    periods = parsed.get("periods_per_day")
    days = parsed.get("days_per_week")
    lunch = parsed.get("lunch_period")

    return {
        "grade_levels": grades or list(context.get("grade_levels") or []),
        "programs": programs or list(context.get("programs") or []),
        "constraints": constraints,
        "preferences": preferences,
        "days_per_week": int(days) if isinstance(days, int) and 3 <= days <= 6 else None,
        "periods_per_day": int(periods) if isinstance(periods, int) and 1 <= periods <= 12 else None,
        "lunch_period": int(lunch) if isinstance(lunch, int) and 1 <= lunch <= 12 else None,
        "used_ai": bool(parsed.get("used_ai", False)),
        "model": parsed.get("model", "unknown"),
        "interpretation_notes": parsed.get("interpretation_notes", []),
    }


def interpret_schedule_request(text: str, context: dict[str, Any] | None = None) -> dict[str, Any]:
    """Turn a free-text request into validated scheduling parameters."""
    context = context or {}
    text = (text or "").strip()
    if not text:
        return _validate({}, context)

    api_key = os.getenv("GEMINI_API_KEY")
    if api_key:
        try:
            import google.generativeai as genai

            genai.configure(api_key=api_key)
            model = genai.GenerativeModel("gemini-1.5-flash")
            prompt = (
                "You convert a Philippine school scheduling request into JSON.\n"
                f"Allowed grade levels: {GRADE_LEVELS}\n"
                f"Allowed programs/divisions: {PROGRAMS}\n"
                f"Allowed constraints: {list(ALLOWED_CONSTRAINTS)}\n"
                "Return ONLY JSON with keys: grade_levels (list), programs (list), "
                "constraints (object of booleans), preferences (list of short strings), "
                "days_per_week (int|null), periods_per_day (int|null), lunch_period (int|null). "
                "Do not invent sections, teachers or subjects.\n\n"
                f"Request: {text}"
            )
            response = model.generate_content(prompt)
            raw = (response.text or "").strip()
            raw = re.sub(r"^```(?:json)?|```$", "", raw, flags=re.MULTILINE).strip()
            parsed = json.loads(raw)
            parsed["used_ai"] = True
            parsed["model"] = "gemini-1.5-flash"
            parsed["interpretation_notes"] = ["Interpreted by Gemini 1.5 Flash."]
            return _validate(parsed, context)
        except Exception as exc:  # noqa: BLE001
            fallback = _rule_based(text, context)
            fallback["interpretation_notes"].append(
                f"Gemini unavailable ({type(exc).__name__}); used fallback parser."
            )
            return _validate(fallback, context)

    return _validate(_rule_based(text, context), context)
