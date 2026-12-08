# tests/unit/test_reports.py
"""Unit tests for the pure statistics function behind GET /reports/summary."""
from datetime import datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.schemas.report import CalculationSummary
from app.services.reports import RECENT_LIMIT, compute_summary

BASE = datetime(2026, 1, 1, 12, 0, 0)


def calc(type_, inputs, result, minutes=0):
    return SimpleNamespace(id=uuid4(), type=type_, inputs=inputs, result=result,
                           created_at=BASE + timedelta(minutes=minutes))


def test_empty_summary():
    s = compute_summary([])
    assert s["total_calculations"] == 0
    assert s["most_used_type"] is None
    assert s["average_operands"] is None
    assert s["average_result"] is None
    assert s["min_result"] is None and s["max_result"] is None
    assert s["first_calculation_at"] is None and s["last_calculation_at"] is None
    assert s["recent"] == []
    # every supported type is present with a zero count
    assert set(s["counts_by_type"]) == {
        "addition", "subtraction", "multiplication", "division", "power", "modulus"}
    assert all(v == 0 for v in s["counts_by_type"].values())
    CalculationSummary(**s)  # validates against the response schema


def test_summary_statistics():
    calcs = [
        calc("addition", [1, 2, 3], 6, minutes=0),
        calc("addition", [10, 20], 30, minutes=1),
        calc("power", [2, 3], 8, minutes=2),
        calc("modulus", [10, 4], 2, minutes=3),
    ]
    s = compute_summary(calcs)
    assert s["total_calculations"] == 4
    assert s["counts_by_type"]["addition"] == 2
    assert s["counts_by_type"]["power"] == 1
    assert s["counts_by_type"]["division"] == 0
    assert s["most_used_type"] == "addition"
    assert s["average_operands"] == pytest.approx(9 / 4)
    assert s["average_operand_value"] == pytest.approx(55 / 9, abs=1e-4)
    assert s["average_result"] == pytest.approx(11.5)
    assert s["min_result"] == 2 and s["max_result"] == 30
    assert s["first_calculation_at"] == BASE
    assert s["last_calculation_at"] == BASE + timedelta(minutes=3)
    assert [r["type"] for r in s["recent"]] == ["modulus", "power", "addition", "addition"]
    CalculationSummary(**s)


def test_most_used_tie_is_alphabetical():
    s = compute_summary([calc("subtraction", [5, 1], 4), calc("division", [4, 2], 2)])
    assert s["most_used_type"] == "division"


def test_recent_is_limited_and_newest_first():
    calcs = [calc("addition", [i, 1], i + 1, minutes=i) for i in range(RECENT_LIMIT + 3)]
    s = compute_summary(calcs)
    assert len(s["recent"]) == RECENT_LIMIT
    assert s["recent"][0]["result"] == RECENT_LIMIT + 3


def test_null_results_are_ignored_in_result_stats():
    s = compute_summary([calc("addition", [1, 1], None), calc("addition", [2, 2], 4)])
    assert s["average_result"] == 4
    assert s["min_result"] == 4
    assert s["average_operands"] == 2
