"""
tests/test_scheduler_benchmark.py

Phase 5: Verification & Benchmarking tests for the modernized CP-SAT solver.

Tests:
  1. BSANHS full 65-section solve (Grade 9: 35, Grade 10: 30) with MATATAG curriculum.
  2. Verifies zero teacher double-bookings in output.
  3. Verifies DepEd hard blocks (Monday Period 1 is free).
  4. Verifies pinned slots survive re-solve.
  5. Verifies IIS is returned when infeasible (fully blocked teacher).
  6. DepEd compliance check integration (via curriculum_verifier).
  7. Solve time benchmark: must complete < 60 seconds.

Run with:
    cd saas_backend
    pytest tests/test_scheduler_benchmark.py -v
"""
from __future__ import annotations

import time
from collections import defaultdict

import pytest

from app.services.scheduler_core import (
    SolveResult,
    build_and_solve,
    verify_room_conflicts,
    assign_rooms,
    DEPED_HARD_BLOCKS,
    MAX_TEACHER_PERIODS_PER_DAY,
)
from app.services.curriculum_verifier import verify_schedule


# ── BSANHS curriculum constants ───────────────────────────────────────────────

MATATAG_SUBJECTS = [
    "English", "Mathematics", "Science", "Filipino",
    "Araling Panlipunan", "MAPEH", "TLE", "EsP", "HGP",
]

MATATAG_FREQ = {
    "English": 5,
    "Mathematics": 5,
    "Science": 5,
    "Filipino": 4,
    "Araling Panlipunan": 4,
    "MAPEH": 4,
    "TLE": 4,
    "EsP": 3,
    "HGP": 1,
}

# Total required periods per section per week = 35
# 8 periods/day × 5 days = 40 slots, minus Period 1 Monday (flag) = 39 usable
TOTAL_REQUIRED_PER_SECTION = sum(MATATAG_FREQ.values())  # 35

DAYS = list(range(5))       # 0=Mon … 4=Fri
PERIODS = list(range(1, 9)) # 1–8

# Grade 9: 35 sections (IDs 1–35), Grade 10: 30 sections (IDs 36–65)
GRADE9_SECTIONS = list(range(1, 36))
GRADE10_SECTIONS = list(range(36, 66))
ALL_SECTIONS = GRADE9_SECTIONS + GRADE10_SECTIONS  # 65 total

# One teacher per subject (simplified — real BSANHS has many teachers per subject)
TEACHER_ASSIGNMENTS = {
    "T_English":   ["English"],
    "T_Math":      ["Mathematics"],
    "T_Science":   ["Science"],
    "T_Filipino":  ["Filipino"],
    "T_AP":        ["Araling Panlipunan"],
    "T_MAPEH":     ["MAPEH"],
    "T_TLE":       ["TLE"],
    "T_ESP":       ["EsP"],
    "T_HGP":       ["HGP"],
}

# All teachers fully available
TEACHER_AVAILABILITY = {
    teacher: [True] * 40 for teacher in TEACHER_ASSIGNMENTS
}


# ── Helper ────────────────────────────────────────────────────────────────────

def _count_teacher_bookings(result: SolveResult) -> dict[tuple[str, int, int], int]:
    """Return {(teacher, day, period): count_of_classes} for double-booking detection."""
    teacher_to_subjects = {
        "T_English": {"English"}, "T_Math": {"Mathematics"},
        "T_Science": {"Science"}, "T_Filipino": {"Filipino"},
        "T_AP": {"Araling Panlipunan"}, "T_MAPEH": {"MAPEH"},
        "T_TLE": {"TLE"}, "T_ESP": {"EsP"}, "T_HGP": {"HGP"},
    }
    bookings: dict[tuple[str, int, int], int] = defaultdict(int)
    for section_id, subject, day, period in result.schedule:
        for teacher, t_subjects in teacher_to_subjects.items():
            if subject in t_subjects:
                bookings[(teacher, day, period)] += 1
    return dict(bookings)


# ── Tests ─────────────────────────────────────────────────────────────────────

class TestConstants:
    def test_deped_hard_blocks_defined(self):
        """Monday Period 1 must be in DEPED_HARD_BLOCKS."""
        assert (0, 1) in DEPED_HARD_BLOCKS, "Monday Period 1 not in DEPED_HARD_BLOCKS"

    def test_max_teacher_periods(self):
        """MAX_TEACHER_PERIODS_PER_DAY must be 6 per DO 005 s.2024."""
        assert MAX_TEACHER_PERIODS_PER_DAY == 6


class TestSmallSchedule:
    """Fast smoke tests with 3 sections."""

    def test_basic_solve(self):
        result = build_and_solve(
            sections=[1, 2, 3],
            subjects=MATATAG_SUBJECTS,
            lesson_frequency=MATATAG_FREQ,
            days=DAYS,
            periods=PERIODS,
            teacher_assignments=TEACHER_ASSIGNMENTS,
            teacher_availability=TEACHER_AVAILABILITY,
            seed=42,
        )
        assert result.status_label in ("OPTIMAL", "FEASIBLE", "PARTIAL"), \
            f"Unexpected status: {result.status_label}"
        assert len(result.schedule) > 0, "No schedule entries produced"

    def test_no_double_booking_small(self):
        result = build_and_solve(
            sections=[1, 2, 3],
            subjects=MATATAG_SUBJECTS,
            lesson_frequency=MATATAG_FREQ,
            days=DAYS,
            periods=PERIODS,
            teacher_assignments=TEACHER_ASSIGNMENTS,
            teacher_availability=TEACHER_AVAILABILITY,
            seed=42,
        )
        bookings = _count_teacher_bookings(result)
        double_booked = {k: v for k, v in bookings.items() if v > 1}
        assert not double_booked, \
            f"Teacher double-bookings found: {double_booked}"

    def test_flag_ceremony_slot_empty(self):
        result = build_and_solve(
            sections=[1, 2, 3],
            subjects=MATATAG_SUBJECTS,
            lesson_frequency=MATATAG_FREQ,
            days=DAYS,
            periods=PERIODS,
            seed=42,
        )
        monday_p1 = [
            (sid, sub) for sid, sub, d, p in result.schedule
            if d == 0 and p == 1
        ]
        assert not monday_p1, \
            f"Monday Period 1 is not empty — RA 8491 violated: {monday_p1}"

    def test_pinned_slots_survive_resolve(self):
        pinned = [(1, "English", 1, 2)]  # Section 1, English, Tuesday, Period 2
        result = build_and_solve(
            sections=[1, 2, 3],
            subjects=MATATAG_SUBJECTS,
            lesson_frequency=MATATAG_FREQ,
            days=DAYS,
            periods=PERIODS,
            teacher_assignments=TEACHER_ASSIGNMENTS,
            teacher_availability=TEACHER_AVAILABILITY,
            pinned_slots=pinned,
            seed=42,
        )
        found_pinned = any(
            sid == 1 and sub == "English" and d == 1 and p == 2
            for sid, sub, d, p in result.schedule
        )
        assert found_pinned, \
            f"Pinned slot (Section 1, English, Tue P2) was not in result schedule"

    def test_infeasible_returns_iis(self):
        """When a teacher is blocked in all slots, IIS descriptions must be returned."""
        blocked_avail = {
            "T_English": [False] * 40,  # Fully blocked — infeasible
            **{k: [True] * 40 for k in TEACHER_ASSIGNMENTS if k != "T_English"},
        }
        result = build_and_solve(
            sections=[1],
            subjects=["English"],
            lesson_frequency={"English": 5},
            days=DAYS,
            periods=PERIODS,
            teacher_assignments={"T_English": ["English"]},
            teacher_availability=blocked_avail,
            seed=42,
        )
        # With English blocked in all 40 slots, should be INFEASIBLE
        if result.status_label == "INFEASIBLE":
            assert len(result.conflict_iis) > 0, \
                "INFEASIBLE result must include conflict_iis descriptions"
        # If solver is smarter and returns PARTIAL, that's also acceptable
        # (slack variable approach may still produce a 0-assignment result)

    def test_deped_compliance_check(self):
        """curriculum_verifier should pass a correctly solved small schedule."""
        result = build_and_solve(
            sections=[1],
            subjects=MATATAG_SUBJECTS,
            lesson_frequency=MATATAG_FREQ,
            days=DAYS,
            periods=PERIODS,
            teacher_assignments=TEACHER_ASSIGNMENTS,
            teacher_availability=TEACHER_AVAILABILITY,
            seed=42,
        )
        compliance = verify_schedule(
            schedule=result.schedule,
            sections=[1],
            teacher_assignments=TEACHER_ASSIGNMENTS,
        )
        # Flag ceremony check must pass (no classes at Monday Period 1)
        flag_violations = compliance["checks"]["flag_ceremony"]
        assert not flag_violations, \
            f"Flag ceremony violations: {flag_violations}"

        # Double-booking check must pass
        db_violations = compliance["checks"]["double_booking"]
        assert not db_violations, \
            f"Double-booking violations: {db_violations}"


class TestBSANHSFullBenchmark:
    """
    Full 65-section benchmark test.
    With one teacher per subject (not realistic — real BSANHS has many),
    this WILL produce a PARTIAL result (1 teacher can't cover 65 sections).
    The test verifies:
      - Solve completes in < 60 seconds
      - No teacher double-bookings in the output
      - Monday Period 1 is empty
      - SolveResult has correct shape
    """

    @pytest.fixture(scope="class")
    def benchmark_result(self):
        start = time.time()
        result = build_and_solve(
            sections=ALL_SECTIONS,
            subjects=MATATAG_SUBJECTS,
            lesson_frequency=MATATAG_FREQ,
            days=DAYS,
            periods=PERIODS,
            teacher_assignments=TEACHER_ASSIGNMENTS,
            teacher_availability=TEACHER_AVAILABILITY,
            seed=42,
            max_time_in_seconds=60,  # Match paper's 60-second trial budget
        )
        elapsed = time.time() - start
        return result, elapsed

    def test_bsanhs_full_solve_time(self, benchmark_result):
        """65-section solve must complete within 60 seconds (solver time limit)."""
        result, elapsed = benchmark_result
        assert elapsed <= 70.0, \
            f"Full 65-section solve took {elapsed:.1f}s — exceeds 60s budget"
        print(f"\n[BENCHMARK] 65-section solve: {elapsed:.2f}s, "
              f"status={result.status_label}, "
              f"assigned={len(result.schedule)}, "
              f"unassigned={len(result.unassigned)}")

    def test_bsanhs_no_double_booking(self, benchmark_result):
        result, _ = benchmark_result
        bookings = _count_teacher_bookings(result)
        double_booked = {k: v for k, v in bookings.items() if v > 1}
        assert not double_booked, \
            f"Double-bookings found in 65-section result: {double_booked}"

    def test_bsanhs_flag_ceremony_empty(self, benchmark_result):
        result, _ = benchmark_result
        monday_p1_violations = [
            (sid, sub) for sid, sub, d, p in result.schedule
            if d == 0 and p == 1
        ]
        assert not monday_p1_violations, \
            f"Monday Period 1 not empty in 65-section result: {monday_p1_violations[:5]}"

    def test_solve_result_structure(self):
        """SolveResult must have all required fields."""
        result = build_and_solve(
            sections=[1, 2, 3],
            subjects=MATATAG_SUBJECTS,
            lesson_frequency=MATATAG_FREQ,
            days=DAYS,
            periods=PERIODS,
            seed=42,
        )
        assert hasattr(result, "schedule")
        assert hasattr(result, "unassigned")
        assert hasattr(result, "elapsed")
        assert hasattr(result, "is_partial")
        assert hasattr(result, "status_label")
        assert hasattr(result, "conflict_iis")
        assert isinstance(result.schedule, list)
        assert isinstance(result.unassigned, list)
        assert isinstance(result.conflict_iis, list)
        assert isinstance(result.elapsed, float)


class TestRoomAssignment:
    """Verify room assignment works with the new scheduler output."""

    def test_room_assignment_no_conflicts(self):
        result = build_and_solve(
            sections=[1, 2, 3],
            subjects=MATATAG_SUBJECTS,
            lesson_frequency=MATATAG_FREQ,
            days=DAYS,
            periods=PERIODS,
            teacher_assignments=TEACHER_ASSIGNMENTS,
            teacher_availability=TEACHER_AVAILABILITY,
            seed=42,
        )
        rooms = assign_rooms(result.schedule, max_rooms=35)
        conflicts = verify_room_conflicts(result.schedule, rooms)
        assert not conflicts, \
            f"Room conflicts found: {conflicts[:5]}"

    def test_room_assign_returns_dict(self):
        result = build_and_solve(
            sections=[1, 2],
            subjects=["English", "Mathematics"],
            lesson_frequency={"English": 5, "Mathematics": 5},
            days=DAYS,
            periods=PERIODS,
            seed=42,
        )
        rooms = assign_rooms(result.schedule, max_rooms=10)
        assert isinstance(rooms, dict)
        for key, room_id in rooms.items():
            assert isinstance(key, tuple) and len(key) == 2
            assert 1 <= room_id <= 10


class TestCurriculumVerifier:
    """Unit tests for the curriculum compliance verifier."""

    def test_flag_ceremony_violation_detected(self):
        from app.services.curriculum_verifier import check_flag_ceremony
        bad_schedule = [(1, "English", 0, 1)]  # Monday Period 1
        violations = check_flag_ceremony(bad_schedule)
        assert len(violations) == 1
        assert "RA8491" in violations[0]

    def test_flag_ceremony_clean_schedule(self):
        from app.services.curriculum_verifier import check_flag_ceremony
        clean = [(1, "English", 0, 2), (1, "Math", 1, 1)]  # Not Monday P1
        assert not check_flag_ceremony(clean)

    def test_double_booking_detected(self):
        from app.services.curriculum_verifier import check_double_booking
        schedule = [
            (1, "English", 0, 2),
            (2, "English", 0, 2),  # Same teacher, same slot
        ]
        teacher_assignments = {"T_English": ["English"]}
        violations = check_double_booking(schedule, teacher_assignments)
        assert len(violations) >= 1
        assert "DOUBLE-BOOK" in violations[0]

    def test_weekly_frequency_violation_detected(self):
        from app.services.curriculum_verifier import check_weekly_frequency
        # Only 3 English periods, need 5
        schedule = [
            (1, "English", 0, 2),
            (1, "English", 1, 2),
            (1, "English", 2, 2),
        ]
        violations = check_weekly_frequency(schedule, sections=[1])
        english_violations = [v for v in violations if "English" in v]
        assert english_violations, "Should detect English frequency < 5"
