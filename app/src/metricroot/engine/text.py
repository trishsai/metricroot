"""Whitespace, null tokens and error tokens, defined once for SQL and Python."""

from __future__ import annotations

# The same characters in both forms. Python's str.strip(WHITESPACE) and the SQL
# expression from trim_sql() remove exactly the same things.
_RANGES = [(0x09, 0x0D), (0x1C, 0x20), (0x85, 0x85), (0xA0, 0xA0), (0x1680, 0x1680), (0x2000, 0x200B),
           (0x2028, 0x2029), (0x202F, 0x202F), (0x205F, 0x205F), (0x3000, 0x3000), (0xFEFF, 0xFEFF)]

WHITESPACE = "".join(chr(c) for lo, hi in _RANGES for c in range(lo, hi + 1))

WS_CLASS = "[" + "".join(
    f"\\x{{{lo:04x}}}" if lo == hi else f"\\x{{{lo:04x}}}-\\x{{{hi:04x}}}" for lo, hi in _RANGES
) + "]"

# What means "no value" in a number or date column.
NULL_TOKENS = ("", "null", "n/a", "na", "-", "--", "\u2014", "\u2013", "nan", "none", "nil", "\\n")

# What spreadsheets write into a cell when a formula fails. "#uncalculated!" is
# Metricroot's own marker for a formula that was saved without a value.
ERROR_TOKENS = ("#ref!", "#value!", "#div/0!", "#name?", "#num!", "#null!", "#n/a", "#spill!", "#calc!",
                "#getting_data", "#field!", "#blocked!", "#connect!", "#busy!", "#unknown!", "#uncalculated!")

# A key part that means "no key". Deliberately narrower than NULL_TOKENS: "NA",
# "None" and "-" can be real identifiers.
KEY_NULL_TOKENS = ("", "null", "\\n", "n/a") + ERROR_TOKENS


def strip(value: str | None) -> str:
    return "" if value is None else value.strip(WHITESPACE)


def trim_sql(expr: str) -> str:
    return f"regexp_replace({expr}, '^{WS_CLASS}+|{WS_CLASS}+$', '', 'g')"


def in_list(expr: str, values) -> str:
    quoted = ", ".join("'" + v.replace("'", "''") + "'" for v in values)
    return f"{expr} IN ({quoted})"


def plural(count: int, one: str, many: str | None = None) -> str:
    return f"{count:,} {one if count == 1 else (many or one + 's')}"
