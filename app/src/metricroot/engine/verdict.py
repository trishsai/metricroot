"""The verdict rules. This is the only place they live.

unreliable  any critical check, or |unexplained| above the tolerance
caution     otherwise, any caution check, or any record that could not be
            matched one to one (the "uncertain" class)
reliable    otherwise

New and removed records are ordinary results and do not lower the verdict.
Information checks never do.
"""

from __future__ import annotations

from decimal import Decimal

from .fmt import plain
from .text import plural

TITLES = {"reliable": "Totals reconcile", "caution": "Read with care", "unreliable": "Do not rely on this"}

RULES = [
    "Do not rely on this: any critical check, or an unexplained amount larger than the tolerance.",
    "Read with care: otherwise, any caution check, or any record that could not be matched one to one.",
    "Totals reconcile: otherwise. New and removed records and information checks do not lower the verdict.",
]


def decide(checks: list[dict], unexplained: Decimal, tolerance: Decimal, uncertain: int) -> dict:
    critical = [c["title"] for c in checks if c["severity"] == "critical"]
    caution = [c["title"] for c in checks if c["severity"] == "caution"]
    if critical or abs(unexplained) > tolerance:
        level = "unreliable"
        reasons = critical + caution
        if not critical:
            reasons.insert(0, f"{plain(unexplained)} of the change is not explained by any record")
    elif caution or uncertain:
        level = "caution"
        reasons = caution or [f"{plural(uncertain, 'record')} could not be matched one to one"]
    else:
        level = "reliable"
        reasons = ["No repeated keys or unreadable values affect the result, and the totals reconcile."]
    return {"level": level, "title": TITLES[level], "reasons": reasons}
