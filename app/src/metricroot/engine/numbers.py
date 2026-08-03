"""Turning text into exact numbers.

The rules, in one place:

* surrounding whitespace is ignored;
* blank and null tokens (NULL, N/A, NA, -, nan, none ...) are null;
* one currency symbol or code, thousands separators, one sign (+, -, U+2212,
  leading or trailing) or accounting parentheses, a percent sign (the number is
  taken as shown) and an exponent are accepted;
* everything else is *unreadable*, never null;
* values become DECIMAL(38,10); more than ten decimal places are rounded half
  away from zero, and magnitudes of 10^21 or more are unreadable.

``style`` is "en" (1,234.56) or "eu" (1.234,56). Values that were numbers
already (Parquet, xlsx number cells) ignore the style.
"""

from __future__ import annotations

from decimal import Decimal

from .text import NULL_TOKENS, in_list, trim_sql

DECIMAL = "DECIMAL(38,10)"
LIMIT = Decimal(10) ** 21
_LIMIT_SQL = f"'{LIMIT:f}'::{DECIMAL}"

_SPACE = "[ \\x{00a0}\\x{202f}\\x{2009}']"
_GAP = "[\\s\\x{00a0}\\x{2000}-\\x{200b}\\x{202f}]*"
_CURRENCY = ("(?:US\\$|A\\$|C\\$|NZ\\$|HK\\$|S\\$|R\\$|[$\u20ac\u00a3\u00a5\u20b9\u20a9\u20bd\u20ba\u20ab\u0e3f"
             "\u20aa\u20b1\u20a6\u00a2]|(?i:USD|EUR|GBP|JPY|CHF|CAD|AUD|NZD|CNY|INR|SEK|NOK|DKK|PLN|CZK|HUF|BRL"
             "|MXN|ZAR|SGD|HKD|KRW|TRY|AED|SAR|ILS|THB|IDR|PHP|MYR|RON|BGN|kr|z\u0142|K\u010d|Ft|Rs\\.?|Fr\\.))")
_SIGN = "([+\\-\u2212])?"

NUMBER_EN = ("(?:(?:[1-9]\\d{0,2}(?:,\\d{3})+|[1-9]\\d?(?:,\\d{2})+,\\d{3}|[1-9]\\d{0,2}(?:" + _SPACE
             + "\\d{3})+|\\d+)(?:\\.\\d*)?|\\.\\d+)(?:[eE][+\\-]?\\d{1,3})?")
NUMBER_EU = ("(?:(?:[1-9]\\d{0,2}(?:\\.\\d{3})+|[1-9]\\d{0,2}(?:" + _SPACE
             + "\\d{3})+|\\d+)(?:,\\d*)?|,\\d+)(?:[eE][+\\-]?\\d{1,3})?")
NATIVE = "[+\\-]?(?:\\d+(?:\\.\\d*)?|\\.\\d+)(?:[eE][+\\-]?\\d{1,3})?"

# Most cells are nothing but digits with an optional decimal mark. They mean the
# same thing to the full pattern, so they can skip it.
_QUICK = {"en": r"-?\d{1,15}(?:\.\d{1,10})?", "eu": r"-?\d{1,15}(?:,\d{1,10})?"}

_GROUPS = ["c0", "lp", "s1", "c1", "s2", "num", "p1", "c2", "s3", "p2", "rp"]


def pattern(style: str) -> str:
    number = NUMBER_EU if style == "eu" else NUMBER_EN
    g = _GAP
    return (f"^({_CURRENCY})?{g}(\\()?{g}{_SIGN}{g}({_CURRENCY})?{g}{_SIGN}{g}({number}){g}(%)?{g}({_CURRENCY})?{g}{_SIGN}{g}"
            f"(%)?{g}(\\))?$")


def _plain(style: str) -> str:
    """SQL that removes grouping from the matched digits."""
    expr = "g.num"
    group_marks = [" ", "\u00a0", "\u202f", "\u2009", "''", "." if style == "eu" else ","]
    for mark in group_marks:
        expr = f"replace({expr}, '{mark}', '')"
    return f"replace({expr}, ',', '.')" if style == "eu" else expr


_VALID = ("g.num <> '' "
          "AND (g.s1 <> '')::INT + (g.s2 <> '')::INT + (g.s3 <> '')::INT <= 1 "
          "AND (g.lp = '') = (g.rp = '') "
          "AND NOT (g.lp <> '' AND (g.s1 <> '' OR g.s2 <> '' OR g.s3 <> '')) "
          "AND (g.c0 <> '')::INT + (g.c1 <> '')::INT + (g.c2 <> '')::INT <= 1 "
          "AND NOT (g.p1 <> '' AND g.p2 <> '')")
_NEGATIVE = ("g.lp <> '' OR g.s1 IN ('-', '\u2212') OR g.s2 IN ('-', '\u2212') OR g.s3 IN ('-', '\u2212')")


def parse_query(source: str, text: str, style: str, native: str = "false", keep: tuple[str, ...] = ()) -> str:
    """A SELECT over ``source`` giving the columns in ``keep`` plus v, st, pct, rnd.

    st: 0 readable, 1 null, 2 unreadable. ``native`` is a boolean SQL
    expression that is true where the text was a number before we read it.
    """
    kept = "".join(f"{c}, " for c in keep)
    names = ", ".join(f"'{n}'" for n in _GROUPS)
    pat = pattern(style).replace("'", "''")
    is_null = (f"CASE WHEN nat THEN coalesce(t, '') = '' ELSE "
               f"{in_list('coalesce(lower(t), ' + chr(39) * 2 + ')', NULL_TOKENS)} END")
    quick_value = "replace(t, ',', '.')" if style == "eu" else "t"
    return f"""
    SELECT {kept}
           CASE WHEN is_blank OR v IS NULL OR abs(v) >= {_LIMIT_SQL} THEN NULL ELSE v END AS v,
           (CASE WHEN is_blank THEN 1 WHEN v IS NULL OR abs(v) >= {_LIMIT_SQL} THEN 2 ELSE 0 END)::TINYINT AS st,
           NOT is_blank AND pct AS pct,
           NOT is_blank AND v IS NOT NULL AND
             length(rtrim(regexp_extract(n, '\\.(\\d*)', 1), '0'))
             - coalesce(try_cast(regexp_extract(n, '[eE]([+\\-]?\\d+)$', 1) AS INTEGER), 0) > 10 AS rnd
    FROM (
      SELECT {kept} is_blank, pct, n, try_cast(n AS {DECIMAL}) AS v
      FROM (
        SELECT {kept} {is_null} AS is_blank,
               CASE WHEN nat THEN CASE WHEN regexp_full_match(t, '{NATIVE}') THEN t END
                    WHEN quick THEN {quick_value}
                    WHEN {_VALID} THEN (CASE WHEN {_NEGATIVE} THEN '-' ELSE '' END) || {_plain(style)}
               END AS n,
               NOT nat AND (g.p1 <> '' OR g.p2 <> '') AS pct
        FROM (
          SELECT {kept} t, nat, quick,
                 regexp_extract(CASE WHEN nat OR quick THEN '' ELSE coalesce(t, '') END, '{pat}', [{names}]) AS g
          FROM (
            SELECT {kept} t, nat, NOT nat AND coalesce(regexp_full_match(t, '{_QUICK[style]}'), false) AS quick
            FROM (SELECT {kept} {trim_sql(text)} AS t, ({native}) AS nat FROM {source})
          )
        )
      )
    )
    """


def resolve_style(con, source: str, text: str, native: str) -> dict:
    """Evidence about how a column writes its numbers.

    en_only / eu_only count values readable in exactly one style; amb_comma and
    amb_dot count values readable in both but meaning different numbers.
    """
    # A lone decimal mark between digits can be judged by shape: "1.5" reads one
    # way only, "1.234" could be either. Everything else is parsed both ways.
    dot, comma = r"[+\-]?\d{1,15}\.\d{1,10}", r"[+\-]?\d{1,15},\d{1,10}"
    dot_group, comma_group = r"[+\-]?[1-9]\d{0,2}\.\d{3}", r"[+\-]?[1-9]\d{0,2},\d{3}"
    row = con.execute(f"""
        WITH c AS MATERIALIZED (
               SELECT row_number() OVER () AS rn, {trim_sql(text)} AS t FROM {source}
               WHERE NOT ({native}) AND (contains({text}, ',') OR contains({text}, '.'))),
             s AS MATERIALIZED (
               SELECT rn, t, regexp_full_match(t, '{dot}') AS d, regexp_full_match(t, '{comma}') AS m FROM c),
             odd AS MATERIALIZED (SELECT rn, t FROM s WHERE NOT (d OR m)),
             a AS ({parse_query('odd', 't', 'en', keep=('rn', 't'))}),
             b AS ({parse_query('odd', 't', 'eu', keep=('rn',))}),
             quick AS (
               SELECT count(*) FILTER (d AND NOT regexp_full_match(t, '{dot_group}')) AS en_only,
                      count(*) FILTER (m AND NOT regexp_full_match(t, '{comma_group}')) AS eu_only,
                      count(*) FILTER (m AND regexp_full_match(t, '{comma_group}')) AS amb_comma,
                      count(*) FILTER (d AND regexp_full_match(t, '{dot_group}')) AS amb_dot
               FROM s),
             slow AS (
               SELECT count(*) FILTER (a.st = 0 AND b.st <> 0) AS en_only,
                      count(*) FILTER (b.st = 0 AND a.st <> 0) AS eu_only,
                      count(*) FILTER (a.st = 0 AND b.st = 0 AND a.v <> b.v AND contains(a.t, ',')) AS amb_comma,
                      count(*) FILTER (a.st = 0 AND b.st = 0 AND a.v <> b.v AND NOT contains(a.t, ',')) AS amb_dot
               FROM a JOIN b USING (rn))
        SELECT quick.en_only + slow.en_only, quick.eu_only + slow.eu_only,
               quick.amb_comma + slow.amb_comma, quick.amb_dot + slow.amb_dot
        FROM quick, slow
    """).fetchone()
    return dict(zip(("en_only", "eu_only", "amb_comma", "amb_dot"), row))


def choose_style(own: dict, other: dict, delimiter: str | None) -> tuple[str, str]:
    """Pick a style for one column. Returns (style, why) where why is
    "evidence", "mixed", "other-file", "assumed" or "plain"."""
    if own["en_only"] or own["eu_only"]:
        style = "en" if own["en_only"] >= own["eu_only"] else "eu"
        return style, "mixed" if own["en_only"] and own["eu_only"] else "evidence"
    if own["amb_comma"] or own["amb_dot"]:
        if other["en_only"] or other["eu_only"]:
            return ("en" if other["en_only"] >= other["eu_only"] else "eu"), "other-file"
        if own["amb_comma"]:
            return "en", "assumed"
        return ("eu" if delimiter == ";" else "en"), "assumed"
    if other["eu_only"] > other["en_only"]:
        return "eu", "plain"
    return "en", "plain"
