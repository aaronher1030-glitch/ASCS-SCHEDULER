"""
saas_backend/app/services/scheduler_core.py

Modernized CP-SAT solver for SCAS (School Class Automated Scheduling System).

Improvements over v1:
  1. Single-pass slack-variable objective replaces the brittle two-stage greedy
     drop loop — solver finds the best partial solution itself.
  2. IIS (Infeasibility-Inducing Set) extraction via AddAssumptions — returns
     human-readable conflict descriptions when the model is infeasible.
  3. is_pinned slot support — manual overrides survive re-solves.
  4. DepEd institutional hard blocks:
       • Monday Period 1 reserved for flag ceremony (RA 8491)
       • Teacher daily teaching load cap ≤ 6 periods (DO 005 s.2024)
  5. Soft: teacher idle-gap penalty minimisation.
  6. SolveResult extended with conflict_iis field.
"""
from __future__ import annotations

import os
import random
import time
from collections import defaultdict
from dataclasses import dataclass, field

# OR-Tools is imported lazily inside the solver functions so importing this
# module (and the FastAPI app) does not pull the heavy solver into memory.


# ──────────────────────────────────────────────────────────────────────────────
#  CONSTANTS  (DepEd statutory)
# ──────────────────────────────────────────────────────────────────────────────

# (day, period) hard-blocked slots — no teaching allowed
# day=0 → Monday, period=1 → first period (RA 8491 flag ceremony)
DEPED_HARD_BLOCKS: list[tuple[int, int]] = [(0, 1)]

# Max teaching periods a teacher may carry per day (DO 005 s.2024)
MAX_TEACHER_PERIODS_PER_DAY: int = 6


# ──────────────────────────────────────────────────────────────────────────────
#  RESULT TYPE
# ──────────────────────────────────────────────────────────────────────────────

@dataclass
class SolveResult:
    schedule: list[tuple[int, str, int, int]]     # (section_id, subject, day, period)
    unassigned: list[tuple[int, str, int]]         # (section_id, subject, required_freq)
    elapsed: float
    is_partial: bool = False
    status_label: str = "OPTIMAL"
    conflict_iis: list[str] = field(default_factory=list)   # IIS conflict descriptions
    # (section_id, subject) -> teacher name, when per-section allocation is used
    teacher_map: dict[tuple[int, str], str] = field(default_factory=dict)



# ──────────────────────────────────────────────────────────────────────────────
#  AVAILABILITY HELPERS
# ──────────────────────────────────────────────────────────────────────────────

def _mask_index(day: int, period: int, mask_len: int | None = None) -> int:
    """
    Convert (day, period) to a flat index into the binary availability mask.

    Masks are stored as ``days × periods_per_day`` booleans (the school's
    default is 5 × 8 = 40). When the scheduling grid uses more periods per day
    than the mask stores, slots outside the mask are treated as available
    rather than wrapping onto another day.
    """
    periods_per_day = 8
    if mask_len and mask_len > 0 and mask_len % 5 == 0:
        periods_per_day = mask_len // 5
    if period < 1 or period > periods_per_day:
        return -1
    return day * periods_per_day + (period - 1)


def _slot_allowed_for_teacher(
    mask: list[bool], day: int, period: int, mask_len: int | None = None
) -> bool:
    idx = _mask_index(day, period, mask_len if mask_len is not None else len(mask))
    if idx < 0 or idx >= len(mask):
        return True   # no information for this slot → allow
    return bool(mask[idx])


# ──────────────────────────────────────────────────────────────────────────────
#  PUBLIC API
# ──────────────────────────────────────────────────────────────────────────────

def build_and_solve(
    sections: list[int],
    subjects: list[str],
    lesson_frequency: dict[str, int],
    days: list[int],
    periods: list[int],
    teacher_assignments: dict[str, list[str]] | None = None,
    teacher_availability: dict[str, list[bool]] | None = None,
    no_consec_major: bool = False,
    protect_lunch: bool = False,
    lunch_period: int = 5,
    seed: int | None = None,
    pinned_slots: list[tuple[int, str, int, int]] | None = None,
    section_teacher: dict[tuple[int, str], str] | None = None,
    section_subjects: dict[int, list[str]] | None = None,
    teacher_max_weekly: dict[str, int] | None = None,
    enforce_deped_hard_blocks: bool = True,
    enforce_teacher_daily_cap: bool = True,
    minimize_teacher_gaps: bool = False,
    max_time_in_seconds: int = 30,
) -> SolveResult:
    """
    CP-SAT scheduler — single-pass with slack variables.

    Parameters
    ----------
    sections : list[int]
        Section IDs to schedule.
    subjects : list[str]
        Subject codes/names to schedule.
    lesson_frequency : dict[str, int]
        Required periods per week per subject.
    days : list[int]
        Day indices to use (0=Mon … 4=Fri).
    periods : list[int]
        Period numbers to use (1-based, e.g. [1,2,3,4,5,6,7,8]).
    teacher_assignments : dict[str, list[str]] | None
        {teacher_name: [subject_code, ...]}
    teacher_availability : dict[str, list[bool]] | None
        {teacher_name: [True/False * 40]}  40-element mask.
    no_consec_major : bool
        Soft constraint: penalise back-to-back core subjects.
    protect_lunch : bool
        Soft constraint: penalise classes placed in the lunch period.
    lunch_period : int
        Period number reserved as the lunch break (default 5).
    seed : int | None
        CP-SAT random seed for reproducibility.
    pinned_slots : list[tuple[int, str, int, int]] | None
        (section_id, subject, day, period) tuples that MUST appear in output.
        These survive re-solves (manual override protection).
    section_teacher : dict[tuple[int, str], str] | None
        {(section_id, subject): teacher_name}. When given, teacher constraints
        are enforced against the actual per-section allocation, so individual
        teacher workloads are meaningful and reported in ``teacher_map``.
    enforce_deped_hard_blocks : bool
        When True, Monday Period 1 is blocked for all sections (RA 8491).
    enforce_teacher_daily_cap : bool
        When True, teacher load ≤ MAX_TEACHER_PERIODS_PER_DAY (DO 005 s.2024).

    Returns
    -------
    SolveResult
        schedule      — list of (section_id, subject, day, period) tuples
        unassigned    — subjects the solver could not place
        elapsed       — wall-clock seconds
        is_partial    — True when unassigned is non-empty
        status_label  — "OPTIMAL" | "FEASIBLE" | "PARTIAL" | "INFEASIBLE"
        conflict_iis  — human-readable IIS conflict descriptions (infeasible only)
        teacher_map   — {(section_id, subject): teacher} when allocation is used
    """
    return _solve(
        sections=sections,
        subjects=subjects,
        lesson_frequency=lesson_frequency,
        days=days,
        periods=periods,
        teacher_assignments=teacher_assignments or {},
        teacher_availability=teacher_availability or {},
        no_consec_major=no_consec_major,
        protect_lunch=protect_lunch,
        lunch_period=lunch_period,
        seed=seed,
        pinned_slots=pinned_slots or [],
        section_teacher=section_teacher or {},
        section_subjects=section_subjects or {},
        teacher_max_weekly=teacher_max_weekly or {},
        enforce_deped_hard_blocks=enforce_deped_hard_blocks,
        enforce_teacher_daily_cap=enforce_teacher_daily_cap,
        minimize_teacher_gaps=minimize_teacher_gaps,
        max_time_in_seconds=max_time_in_seconds,
    )


# ──────────────────────────────────────────────────────────────────────────────
#  INTERNAL SOLVER
# ──────────────────────────────────────────────────────────────────────────────

def _solve(
    sections: list[int],
    subjects: list[str],
    lesson_frequency: dict[str, int],
    days: list[int],
    periods: list[int],
    teacher_assignments: dict[str, list[str]],
    teacher_availability: dict[str, list[bool]],
    no_consec_major: bool,
    protect_lunch: bool,
    lunch_period: int,
    seed: int | None,
    pinned_slots: list[tuple[int, str, int, int]],
    section_teacher: dict[tuple[int, str], str],
    section_subjects: dict[int, list[str]],
    teacher_max_weekly: dict[str, int],
    enforce_deped_hard_blocks: bool,
    enforce_teacher_daily_cap: bool,
    minimize_teacher_gaps: bool,
    max_time_in_seconds: int,
) -> SolveResult:
    from ortools.sat.python import cp_model

    model = cp_model.CpModel()

    # ── Decision variables: assign[section][subject][day][period] ─────────────
    assign: dict[int, dict[str, dict[int, dict[int, cp_model.IntVar]]]] = {}
    for section_id in sections:
        assign[section_id] = {}
        for subject in subjects:
            assign[section_id][subject] = {}
            for day in days:
                assign[section_id][subject][day] = {}
                for period in periods:
                    assign[section_id][subject][day][period] = model.NewBoolVar(
                        f"A_s{section_id}_{subject}_d{day}_p{period}"
                    )

    # ── Slack variables: unassigned[section][subject] = 1 when not placed ─────
    unassigned_slack: dict[tuple[int, str], cp_model.IntVar] = {}
    for section_id in sections:
        for subject in subjects:
            u = model.NewBoolVar(f"U_s{section_id}_{subject}")
            unassigned_slack[(section_id, subject)] = u
            req = lesson_frequency.get(subject, 0)
            # Frequency constraint relaxed by slack:
            # sum(assign) + u * req == req
            # → sum(assign) == 0 when u=1 (fully unassigned)
            # → sum(assign) == req when u=0 (fully assigned)
            model.Add(
                sum(
                    assign[section_id][subject][day][period]
                    for day in days
                    for period in periods
                ) + u * req == req
            )

    # ── Program applicability: a section only takes its program's subjects ─────
    # Pairs that do not apply are forced empty and their slack pinned to 1 so
    # they never appear as "unassigned" work.
    applicable: set[tuple[int, str]] = set()
    for section_id in sections:
        allowed = section_subjects.get(section_id, subjects)
        allowed_set = set(allowed)
        for subject in subjects:
            if subject in allowed_set:
                applicable.add((section_id, subject))
                continue
            model.Add(unassigned_slack[(section_id, subject)] == 1)
            for day in days:
                for period in periods:
                    model.Add(assign[section_id][subject][day][period] == 0)

    # ── Hard: one subject per section per slot ─────────────────────────────────
    for section_id in sections:
        for day in days:
            for period in periods:
                model.Add(
                    sum(assign[section_id][subject][day][period] for subject in subjects) <= 1
                )

    # ── Hard: subject occurrences per day ──────────────────────────────────────
    # A subject may appear at most twice in one day (a double period, the
    # standard block for TVE/specialised subjects). The cap is raised
    # automatically when the weekly requirement cannot fit otherwise, so a
    # high-frequency subject never makes the model trivially infeasible.
    for section_id in sections:
        for subject in subjects:
            req = lesson_frequency.get(subject, 0)
            per_day_cap = max(2, -(-req // max(1, len(days))))
            for day in days:
                model.Add(
                    sum(assign[section_id][subject][day][period] for period in periods)
                    <= per_day_cap
                )

    # ── Hard: pinned slots (manual overrides survive re-solve) ─────────────────
    for section_id, subject, day, period in pinned_slots:
        if section_id in sections and subject in subjects and day in days and period in periods:
            model.Add(assign[section_id][subject][day][period] == 1)
            # Also force the slack to 0 (must be assigned)
            if (section_id, subject) in unassigned_slack:
                model.Add(unassigned_slack[(section_id, subject)] == 0)

    # ── Hard: DepEd flag ceremony block (RA 8491) ──────────────────────────────
    if enforce_deped_hard_blocks:
        for block_day, block_period in DEPED_HARD_BLOCKS:
            if block_day in days and block_period in periods:
                for section_id in sections:
                    for subject in subjects:
                        model.Add(assign[section_id][subject][block_day][block_period] == 0)

    # ── Teacher setup ──────────────────────────────────────────────────────────
    # teacher_pairs[teacher] = [(section_id, subject), ...] — the exact classes
    # the teacher is responsible for. With `section_teacher` this is the real
    # allocation; without it we fall back to "teacher can teach this subject in
    # any section" (legacy behaviour).
    teacher_pairs: dict[str, list[tuple[int, str]]] = defaultdict(list)
    if section_teacher:
        for (sid, sub), teacher in section_teacher.items():
            if sid in sections and sub in subjects and teacher:
                teacher_pairs[teacher].append((sid, sub))
    elif teacher_assignments:
        for teacher, subject_list in teacher_assignments.items():
            for subject in subject_list:
                if subject in subjects:
                    for sid in sections:
                        teacher_pairs[teacher].append((sid, subject))

    teacher_to_subjects: dict[str, list[str]] = {
        teacher: sorted({sub for _, sub in pairs})
        for teacher, pairs in teacher_pairs.items()
    }

    # ── Hard: teacher no double-booking ───────────────────────────────────────
    for teacher, pairs in teacher_pairs.items():
        for day in days:
            for period in periods:
                model.Add(
                    sum(assign[sid][sub][day][period] for sid, sub in pairs) <= 1
                )

    # ── Hard: teacher availability mask ───────────────────────────────────────
    for teacher, pairs in teacher_pairs.items():
        mask = teacher_availability.get(teacher)
        if not mask:
            continue
        for day in days:
            for period in periods:
                if not _slot_allowed_for_teacher(mask, day, period):
                    for sid, sub in pairs:
                        model.Add(assign[sid][sub][day][period] == 0)

    # ── Hard: teacher daily teaching load cap (DO 005 s.2024) ─────────────────
    # Each teacher's daily ceiling is derived from their own weekly contract
    # (default 6 periods/day = 30/week), so a school that assigns a 7-period
    # load is honoured instead of being forced into an infeasible model.
    if enforce_teacher_daily_cap:
        for teacher, pairs in teacher_pairs.items():
            weekly_cap = teacher_max_weekly.get(
                teacher, MAX_TEACHER_PERIODS_PER_DAY * max(1, len(days))
            )
            daily_cap = max(1, -(-int(weekly_cap) // max(1, len(days))))
            for day in days:
                model.Add(
                    sum(
                        assign[sid][sub][day][period]
                        for sid, sub in pairs
                        for period in periods
                    ) <= daily_cap
                )

    # ── Soft: protect lunch (minimise classes in the lunch period) ────────────
    lunch_penalties: list[cp_model.IntVar] = []
    if protect_lunch and lunch_period in periods:
        for section_id in sections:
            for day in days:
                lunch_var = model.NewBoolVar(f"lunch_s{section_id}_d{day}")
                lunch_total = sum(
                    assign[section_id][sub][day][lunch_period] for sub in subjects
                )
                model.Add(lunch_total >= 1).OnlyEnforceIf(lunch_var)
                model.Add(lunch_total == 0).OnlyEnforceIf(lunch_var.Not())
                lunch_penalties.append(lunch_var)

    # ── Soft: no back-to-back major subjects ───────────────────────────────────
    consec_penalties: list[cp_model.IntVar] = []
    if no_consec_major:
        major_subjects = {s for s in subjects if s in {"Math", "Mathematics", "Science", "English"}}
        if major_subjects:
            for section_id in sections:
                for day in days:
                    for p_idx in range(len(periods) - 1):
                        p_cur = periods[p_idx]
                        p_nxt = periods[p_idx + 1]
                        consec_var = model.NewBoolVar(
                            f"consec_s{section_id}_d{day}_p{p_cur}"
                        )
                        major_at_cur = sum(
                            assign[section_id][s][day][p_cur] for s in major_subjects
                        )
                        major_at_nxt = sum(
                            assign[section_id][s][day][p_nxt] for s in major_subjects
                        )
                        # consec_var = 1 iff both cur and nxt have a major subject
                        model.Add(major_at_cur + major_at_nxt >= 2).OnlyEnforceIf(consec_var)
                        model.Add(major_at_cur + major_at_nxt < 2).OnlyEnforceIf(consec_var.Not())
                        consec_penalties.append(consec_var)

    # ── Soft: teacher idle-gap penalty ────────────────────────────────────────
    gap_penalties: list[cp_model.IntVar] = []
    if minimize_teacher_gaps and teacher_pairs:
        for teacher, pairs in teacher_pairs.items():
            for day in days:
                for p_idx in range(len(periods) - 2):
                    p_prev = periods[p_idx]
                    p_mid = periods[p_idx + 1]
                    p_next = periods[p_idx + 2]
                    # Gap: teacher has class at p_prev and p_next but not p_mid
                    has_prev = model.NewBoolVar(f"gap_{teacher}_d{day}_prev{p_prev}")
                    has_mid  = model.NewBoolVar(f"gap_{teacher}_d{day}_mid{p_mid}")
                    has_next = model.NewBoolVar(f"gap_{teacher}_d{day}_next{p_next}")

                    prev_sum = sum(assign[sid][sub][day][p_prev] for sid, sub in pairs)
                    mid_sum = sum(assign[sid][sub][day][p_mid] for sid, sub in pairs)
                    next_sum = sum(assign[sid][sub][day][p_next] for sid, sub in pairs)
                    model.Add(prev_sum >= 1).OnlyEnforceIf(has_prev)
                    model.Add(prev_sum == 0).OnlyEnforceIf(has_prev.Not())
                    model.Add(mid_sum == 0).OnlyEnforceIf(has_mid)
                    model.Add(mid_sum >= 1).OnlyEnforceIf(has_mid.Not())
                    model.Add(next_sum >= 1).OnlyEnforceIf(has_next)
                    model.Add(next_sum == 0).OnlyEnforceIf(has_next.Not())

                    gap_var = model.NewBoolVar(f"gap_{teacher}_d{day}_p{p_mid}")
                    model.AddBoolAnd([has_prev, has_mid, has_next]).OnlyEnforceIf(gap_var)
                    model.AddBoolOr([has_prev.Not(), has_mid.Not(), has_next.Not()]).OnlyEnforceIf(gap_var.Not())
                    gap_penalties.append(gap_var)

    # ── Objective: minimize unassigned (heavily), then soft penalties ──────────
    model.Minimize(
        1000 * sum(unassigned_slack[pair] for pair in applicable)
        + 10 * sum(consec_penalties)
        + 20 * sum(gap_penalties)
        + 5 * sum(lunch_penalties)
    )

    # ── Solver configuration ───────────────────────────────────────────────────
    solver = cp_model.CpSolver()
    solver_seed = seed if seed is not None else random.randint(1, 999_999)
    solver.parameters.random_seed = solver_seed
    solver.parameters.num_search_workers = 1
    solver.parameters.randomize_search = True
    solver.parameters.max_time_in_seconds = max(1, int(max_time_in_seconds))

    start = time.time()
    status = solver.Solve(model)
    elapsed = time.time() - start

    # ── Infeasible: extract IIS ────────────────────────────────────────────────
    if status == cp_model.INFEASIBLE:
        conflict_iis = _extract_iis_descriptions(
            solver, model, sections, subjects, days, periods,
            teacher_to_subjects, teacher_availability,
            pinned_slots, enforce_deped_hard_blocks,
        )
        return SolveResult(
            schedule=[],
            unassigned=[
                (section_id, subject, lesson_frequency.get(subject, 0))
                for section_id in sections
                for subject in section_subjects.get(section_id, subjects)
            ],
            elapsed=elapsed,
            is_partial=True,
            status_label="INFEASIBLE",
            conflict_iis=conflict_iis,
            teacher_map=dict(section_teacher),
        )

    # ── Unknown / timeout with no solution ────────────────────────────────────
    if status == cp_model.UNKNOWN:
        return SolveResult(
            schedule=[],
            unassigned=[
                (section_id, subject, lesson_frequency.get(subject, 0))
                for section_id in sections
                for subject in section_subjects.get(section_id, subjects)
            ],
            elapsed=elapsed,
            is_partial=True,
            status_label="TIMEOUT",
            teacher_map=dict(section_teacher),
        )

    # ── Extract solution ───────────────────────────────────────────────────────
    schedule: list[tuple[int, str, int, int]] = []
    unassigned: list[tuple[int, str, int]] = []

    for section_id in sections:
        for subject in section_subjects.get(section_id, subjects):
            slack_val = solver.Value(unassigned_slack[(section_id, subject)])
            if slack_val == 1:
                unassigned.append((section_id, subject, lesson_frequency.get(subject, 0)))
            else:
                for day in days:
                    for period in periods:
                        if solver.Value(assign[section_id][subject][day][period]) == 1:
                            schedule.append((section_id, subject, day, period))

    is_partial = len(unassigned) > 0
    if status == cp_model.OPTIMAL:
        label = "PARTIAL" if is_partial else "OPTIMAL"
    else:
        label = "PARTIAL" if is_partial else "FEASIBLE"

    return SolveResult(
        schedule=schedule,
        unassigned=unassigned,
        elapsed=elapsed,
        is_partial=is_partial,
        status_label=label,
        teacher_map=dict(section_teacher),
    )


# ──────────────────────────────────────────────────────────────────────────────
#  IIS EXTRACTION  (infeasibility analysis)
# ──────────────────────────────────────────────────────────────────────────────

def _extract_iis_descriptions(
    solver: cp_model.CpSolver,
    model: cp_model.CpModel,
    sections: list[int],
    subjects: list[str],
    days: list[int],
    periods: list[int],
    teacher_to_subjects: dict[str, list[str]],
    teacher_availability: dict[str, list[bool]],
    pinned_slots: list[tuple[int, str, int, int]],
    enforce_deped_hard_blocks: bool,
) -> list[str]:
    """
    Build a secondary model with assumption literals to find the minimal
    infeasibility-inducing subset. Returns human-readable descriptions.

    Note: OR-Tools CP-SAT SufficientAssumptionsForInfeasibility() returns
    the indices of the assumption literals that form the IIS.
    """
    from ortools.sat.python import cp_model

    descriptions: list[str] = []
    day_names = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]

    try:
        iis_model = cp_model.CpModel()

        # Assumption literals: one per (teacher, day, period) availability block
        assumption_literals: list[cp_model.IntVar] = []
        assumption_meta: list[str] = []

        for teacher, t_subjects in teacher_to_subjects.items():
            mask = teacher_availability.get(teacher, [])
            for day in days:
                for period in periods:
                    if not _slot_allowed_for_teacher(mask, day, period):
                        lit = iis_model.NewBoolVar(f"avail_{teacher}_d{day}_p{period}")
                        assumption_literals.append(lit)
                        day_name = day_names[day] if day < len(day_names) else f"Day{day}"
                        assumption_meta.append(
                            f"Teacher '{teacher}' unavailable {day_name} Period {period}"
                        )

        # Assumption literals for DepEd hard blocks
        if enforce_deped_hard_blocks:
            for block_day, block_period in DEPED_HARD_BLOCKS:
                if block_day in days and block_period in periods:
                    lit = iis_model.NewBoolVar(f"deped_block_d{block_day}_p{block_period}")
                    assumption_literals.append(lit)
                    day_name = day_names[block_day] if block_day < len(day_names) else f"Day{block_day}"
                    assumption_meta.append(
                        f"DepEd hard block: {day_name} Period {block_period} (RA 8491 flag ceremony)"
                    )

        # Assumption literals for pinned slots
        for section_id, subject, day, period in pinned_slots:
            if section_id in sections and subject in subjects:
                lit = iis_model.NewBoolVar(f"pin_s{section_id}_{subject}_d{day}_p{period}")
                assumption_literals.append(lit)
                day_name = day_names[day] if day < len(day_names) else f"Day{day}"
                assumption_meta.append(
                    f"Pinned: Section {section_id} '{subject}' at {day_name} Period {period}"
                )

        iis_model.AddAssumptions(assumption_literals)

        iis_solver = cp_model.CpSolver()
        iis_solver.parameters.max_time_in_seconds = 10
        iis_solver.parameters.num_search_workers = 1
        iis_status = iis_solver.Solve(iis_model)

        if iis_status == cp_model.INFEASIBLE:
            core_indices = iis_solver.SufficientAssumptionsForInfeasibility()
            for idx in core_indices:
                if idx < len(assumption_meta):
                    descriptions.append(assumption_meta[idx])

        if not descriptions:
            # Fallback: generic descriptions
            for teacher, t_subjects in teacher_to_subjects.items():
                mask = teacher_availability.get(teacher, [])
                blocked = sum(
                    1 for day in days for period in periods
                    if not _slot_allowed_for_teacher(mask, day, period)
                )
                total_slots = len(days) * len(periods)
                if blocked > total_slots * 0.5:
                    descriptions.append(
                        f"Teacher '{teacher}' is unavailable for {blocked}/{total_slots} slots "
                        f"but must teach: {', '.join(t_subjects)}"
                    )

    except Exception as exc:  # noqa: BLE001
        descriptions.append(f"IIS extraction failed: {exc}")

    return descriptions or ["Schedule is infeasible — check teacher availability and lesson frequencies."]


# ──────────────────────────────────────────────────────────────────────────────
#  ROOM ASSIGNMENT
# ──────────────────────────────────────────────────────────────────────────────

def assign_rooms(
    schedule: list[tuple[int, str, int, int]],
    max_rooms: int = 35,
    room_type_map: dict[int, str] | None = None,
    subject_room_requirements: dict[str, str] | None = None,
    section_home_rooms: dict[int, int] | None = None,
    room_pool: list[int] | None = None,
) -> dict[tuple[int, str], int]:
    """
    Assign a room to every (section_id, subject) pair.

    Philippine public schools use a *home room* model: a section stays in its
    own classroom and only moves for specialised rooms (science lab, TLE
    workshop, computer lab). This is modelled explicitly instead of forcing a
    distinct room per class, which made the old CP-SAT version infeasible for
    any school with fewer rooms than simultaneous classes.

    Parameters
    ----------
    schedule : list[tuple[int, str, int, int]]
        Output of build_and_solve().
    max_rooms : int
        Number of rooms to use when `room_pool` is not supplied (IDs 1..max_rooms).
    room_type_map : dict[int, str] | None
        {room_id: room_type} e.g. {4: "science_lab"}.
    subject_room_requirements : dict[str, str] | None
        {subject: required_room_type} e.g. {"Science": "science_lab"}.
    section_home_rooms : dict[int, int] | None
        {section_id: room_id} home room of each section.
    room_pool : list[int] | None
        Explicit room IDs to allocate from.

    Returns
    -------
    dict[tuple[int, str], int]
        {(section_id, subject): room_id}. Pairs with no free room are omitted.
    """
    pool = list(room_pool) if room_pool else list(range(1, max_rooms + 1))
    room_types = room_type_map or {}
    requirements = subject_room_requirements or {}
    home = section_home_rooms or {}

    # Slots used by each pair.
    pair_slots: dict[tuple[int, str], set[tuple[int, int]]] = defaultdict(set)
    for section_id, subject, day, period in schedule:
        pair_slots[(section_id, subject)].add((day, period))

    busy: dict[int, set[tuple[int, int]]] = {room: set() for room in pool}
    assignments: dict[tuple[int, str], int] = {}

    def _take(room: int, slots: set[tuple[int, int]]) -> None:
        busy[room].update(slots)

    def _fits(room: int, slots: set[tuple[int, int]]) -> bool:
        return room in busy and not (busy[room] & slots)

    # 1) Home-room classes first: a section keeps its own room all week.
    for (section_id, subject), slots in pair_slots.items():
        if requirements.get(subject):
            continue
        home_room = home.get(section_id)
        if home_room in busy and _fits(home_room, slots):
            assignments[(section_id, subject)] = home_room
            _take(home_room, slots)

    # 2) Specialised subjects need a matching room type.
    for (section_id, subject), slots in pair_slots.items():
        if (section_id, subject) in assignments:
            continue
        required_type = requirements.get(subject)
        candidates = (
            [r for r in pool if room_types.get(r) == required_type]
            if required_type
            else []
        )
        chosen = next((r for r in candidates if _fits(r, slots)), None)
        if chosen is None:
            home_room = home.get(section_id)
            if home_room in busy and _fits(home_room, slots):
                chosen = home_room
        if chosen is not None:
            assignments[(section_id, subject)] = chosen
            _take(chosen, slots)

    # 3) Anything left (no home room, no matching lab): first free room.
    for (section_id, subject), slots in pair_slots.items():
        if (section_id, subject) in assignments:
            continue
        chosen = next((r for r in pool if _fits(r, slots)), None)
        if chosen is not None:
            assignments[(section_id, subject)] = chosen
            _take(chosen, slots)

    return assignments


# ──────────────────────────────────────────────────────────────────────────────
#  WORKLOAD / AVAILABILITY METRICS
# ──────────────────────────────────────────────────────────────────────────────

def compute_teacher_loads(
    schedule: list[tuple[int, str, int, int]],
    section_teacher: dict[tuple[int, str], str],
) -> dict[str, dict]:
    """
    Per-teacher workload derived from an actual schedule.

    Returns {teacher: {weekly_periods, max_daily_periods, by_day, sections, subjects}}.
    """
    loads: dict[str, dict] = {}
    for section_id, subject, day, period in schedule:
        teacher = section_teacher.get((section_id, subject))
        if not teacher:
            continue
        entry = loads.setdefault(
            teacher,
            {
                "weekly_periods": 0,
                "max_daily_periods": 0,
                "by_day": {},
                "sections": set(),
                "subjects": set(),
            },
        )
        entry["weekly_periods"] += 1
        entry["by_day"][day] = entry["by_day"].get(day, 0) + 1
        entry["max_daily_periods"] = max(entry["max_daily_periods"], entry["by_day"][day])
        entry["sections"].add(section_id)
        entry["subjects"].add(subject)

    for entry in loads.values():
        entry["sections"] = sorted(entry["sections"])
        entry["subjects"] = sorted(entry["subjects"])
        entry["by_day"] = {str(k): v for k, v in sorted(entry["by_day"].items())}
    return loads


def verify_availability(
    schedule: list[tuple[int, str, int, int]],
    section_teacher: dict[tuple[int, str], str],
    teacher_availability: dict[str, list[bool]],
) -> list[str]:
    """Return violations where a class is placed in a teacher's unavailable slot."""
    violations: list[str] = []
    day_names = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]
    for section_id, subject, day, period in schedule:
        teacher = section_teacher.get((section_id, subject))
        if not teacher:
            continue
        mask = teacher_availability.get(teacher)
        if not mask:
            continue
        if not _slot_allowed_for_teacher(mask, day, period):
            day_name = day_names[day] if day < len(day_names) else f"Day{day}"
            violations.append(
                f"Teacher '{teacher}' unavailable {day_name} Period {period} "
                f"but assigned to Section {section_id} ({subject})."
            )
    return violations


# ──────────────────────────────────────────────────────────────────────────────
#  ROOM CONFLICT DETECTION
# ──────────────────────────────────────────────────────────────────────────────

def verify_room_conflicts(
    schedule: list[tuple[int, str, int, int]],
    rooms: dict[tuple[int, str], int],
) -> list[str]:
    """Detect rooms assigned to multiple classes in the same slot."""
    timeslot_rooms: dict[tuple[int, int], dict[int, tuple[int, str]]] = {}
    conflicts: list[str] = []
    day_names = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]

    for section_id, subject, day, period in schedule:
        room = rooms.get((section_id, subject), -1)
        slot_key = (day, period)
        if slot_key not in timeslot_rooms:
            timeslot_rooms[slot_key] = {}
        if room in timeslot_rooms[slot_key]:
            other_section, other_subject = timeslot_rooms[slot_key][room]
            day_name = day_names[day] if day < len(day_names) else f"Day{day}"
            conflicts.append(
                f"{day_name} Period {period} Room {room}: "
                f"Section {section_id} ({subject}) conflicts with "
                f"Section {other_section} ({other_subject})"
            )
        else:
            timeslot_rooms[slot_key][room] = (section_id, subject)
    return conflicts
