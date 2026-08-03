"""Reading dates well enough to compare and filter on them."""

from __future__ import annotations

from datetime import datetime

from .text import NULL_TOKENS, in_list, trim_sql

ISO = r"\d{4}-\d{1,2}-\d{1,2}(?:[ T]\d{1,2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+\-]\d{2}(?::?\d{2})?)?)?"
YMD_SLASH = r"\d{4}/\d{1,2}/\d{1,2}"
NUMERIC = r"\d{1,2}[./\-]\d{1,2}[./\-]\d{4}"
NAMED = r"(?:\d{1,2}[ \-][A-Za-z]{3,9}[ \-,]+\d{4}|[A-Za-z]{3,9} \d{1,2},? \d{4})"
ANY = f"(?:{ISO}|{YMD_SLASH}|{NUMERIC}|{NAMED})"

_NAMED_FORMATS = ["%d %b %Y", "%d-%b-%Y", "%b %d, %Y", "%b %d %Y", "%d %B %Y", "%B %d, %Y", "%B %d %Y", "%d-%B-%Y"]


def day_first(con, source: str, text: str) -> str | None:
    """"dmy", "mdy" or None when 03/04/2024-style values do not say which."""
    t = trim_sql(text)
    row = con.execute(f"""
        SELECT max(try_cast(regexp_extract(t, '^(\\d+)', 1) AS INTEGER)),
               max(try_cast(regexp_extract(t, '^\\d+[./\\-](\\d+)', 1) AS INTEGER)),
               count(*) FILTER (NOT contains(t, '.')), count(*)
        FROM (SELECT {t} AS t FROM {source}) WHERE regexp_full_match(t, '{NUMERIC}')
    """).fetchone()
    first, second, without_dot, total = row
    if not total:
        return "dmy"
    if first and first > 12:
        return "dmy"
    if second and second > 12:
        return "mdy"
    return "dmy" if not without_dot else None


def timestamp_sql(text: str, order: str | None) -> str:
    """A TIMESTAMP expression, NULL where the text is not a recognised date."""
    t = trim_sql(text)
    formats = ["%Y/%m/%d"] + _NAMED_FORMATS
    if order == "dmy":
        formats += ["%d/%m/%Y", "%d.%m.%Y", "%d-%m-%Y"]
    elif order == "mdy":
        formats += ["%m/%d/%Y", "%m.%d.%Y", "%m-%d-%Y"]
    listed = ", ".join(f"'{f}'" for f in formats)
    return (f"coalesce(CASE WHEN regexp_full_match({t}, '{ISO}') THEN try_cast({t} AS TIMESTAMPTZ)::TIMESTAMP END, "
            f"try_strptime({t}, [{listed}]))")


def is_null_sql(text: str) -> str:
    return in_list(f"coalesce(lower({trim_sql(text)}), '')", NULL_TOKENS)


def parse_value(text: str) -> datetime | None:
    """A date typed into a filter box."""
    value = text.strip()
    try:
        return datetime.fromisoformat(value.replace("/", "-")).replace(tzinfo=None)
    except ValueError:
        pass
    for fmt in _NAMED_FORMATS + ["%d/%m/%Y", "%d.%m.%Y", "%d-%m-%Y", "%m/%d/%Y"]:
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            continue
    return None
