# app/services/reports.py
"""
Usage statistics for a user's calculations.

:func:`compute_summary` is a pure function (no database access) so the
statistics logic can be unit-tested with plain objects; the route only
loads the user's rows and passes them in.
"""

from collections import Counter
from typing import Any, Dict, Iterable, List, Optional

from app.schemas.calculation import CalculationType

RECENT_LIMIT = 5


def _mean(values: List[float]) -> Optional[float]:
    return round(sum(values) / len(values), 4) if values else None


def compute_summary(calculations: Iterable[Any]) -> Dict[str, Any]:
    """
    Build the report for a collection of calculation-like objects.

    Each object needs ``id``, ``type``, ``inputs``, ``result`` and ``created_at``.
    """
    calcs = list(calculations)

    counts = {t.value: 0 for t in CalculationType}
    counts.update(Counter(c.type for c in calcs))

    most_used = None
    if calcs:
        # Highest count wins; ties are broken alphabetically for a stable answer.
        most_used = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]

    operand_counts = [len(c.inputs or []) for c in calcs]
    all_operands = [float(x) for c in calcs for x in (c.inputs or [])]
    results = [float(c.result) for c in calcs if c.result is not None]
    timestamps = [c.created_at for c in calcs if c.created_at is not None]

    recent = sorted(calcs, key=lambda c: c.created_at, reverse=True)[:RECENT_LIMIT]

    return {
        "total_calculations": len(calcs),
        "counts_by_type": counts,
        "most_used_type": most_used,
        "average_operands": _mean(operand_counts),
        "average_operand_value": _mean(all_operands),
        "average_result": _mean(results),
        "min_result": min(results) if results else None,
        "max_result": max(results) if results else None,
        "first_calculation_at": min(timestamps) if timestamps else None,
        "last_calculation_at": max(timestamps) if timestamps else None,
        "recent": [
            {
                "id": c.id,
                "type": c.type,
                "inputs": c.inputs,
                "result": c.result,
                "created_at": c.created_at,
            }
            for c in recent
        ],
    }
