"""Exact numbers as text. Grouping is ",", decimals ".", minus is U+2212."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal, localcontext

MINUS = "\u2212"


def plain(value: Decimal | int | None) -> str:
    """Machine form: no grouping, ASCII minus, no trailing zeros."""
    if value is None:
        return ""
    value = Decimal(value)
    if not value:
        return "0"
    text = f"{value:f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def significant_decimals(value: Decimal) -> int:
    text = plain(value)
    return len(text.split(".")[1]) if "." in text else 0


def decimal_places(con) -> int:
    """How many decimals the data needs, from the parsed measure of both files."""
    found = 0
    for side in ("earlier", "later"):
        row = con.execute(f"""SELECT max(length(rtrim(split_part(m::VARCHAR, '.', 2), '0')))
                              FROM t_{side}""").fetchone()[0]
        found = max(found, row or 0)
    return 0 if found == 0 else 2 if found <= 2 else min(found, 10)


def number(value: Decimal | int | None, places: int) -> str:
    """"1,234.50" with a true minus sign. Never rounds a non-zero value to zero."""
    if value is None:
        return ""
    value = Decimal(value)
    with localcontext() as ctx:
        ctx.prec = 60
        rounded = value.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
        if value and not rounded:
            places = significant_decimals(value)
            rounded = value.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
        sign = MINUS if rounded < 0 else ""
        return sign + f"{abs(rounded):,.{places}f}"


def signed(value: Decimal | int | None, places: int) -> str:
    """Like number(), with "+" on increases."""
    if value is None:
        return ""
    text = number(value, places)
    return "+" + text if Decimal(value) > 0 else text


def percent(earlier: Decimal, delta: Decimal) -> str:
    if not earlier:
        return "n/a"
    value = delta / abs(earlier) * 100
    if not delta:
        return "0.0%"
    if abs(value) < Decimal("0.05"):
        return ("+" if value > 0 else MINUS) + "<0.1%"
    return ("+" if value > 0 else MINUS) + f"{abs(value):,.1f}%"


def sign(value) -> int:
    return (value > 0) - (value < 0)
