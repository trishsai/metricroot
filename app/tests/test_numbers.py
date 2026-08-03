"""Number parsing, one value at a time."""

from __future__ import annotations

from decimal import Decimal

import duckdb
import pytest

from metricroot.engine.numbers import choose_style, parse_query, resolve_style
from metricroot.engine.text import WHITESPACE, trim_sql

READABLE = [
    ("en", "1234", "1234"), ("en", " 1,234.50 ", "1234.5"), ("en", "$1,234.50", "1234.5"),
    ("en", "1 234.5 USD", "1234.5"), ("en", "1'234'567", "1234567"), ("en", "12,34,567.8", "1234567.8"),
    ("en", "(12.50)", "-12.5"), ("en", "($1,200)", "-1200"), ("en", "$(3)", "-3"), ("en", "12.50-", "-12.5"),
    ("en", "-12.5", "-12.5"), ("en", "+12.5", "12.5"), ("en", "\u221212.5", "-12.5"), ("en", "-$5", "-5"),
    ("en", "$-5", "-5"), ("en", "45%", "45"), ("en", "1.2E+3", "1200"), ("en", "2.5e-2", "0.025"),
    ("en", ".5", "0.5"), ("en", "5.", "5"), ("en", "00012", "12"), ("en", "0.125", "0.125"), ("en", "\u00a3 9", "9"),
    ("en", "1234.56 kr", "1234.56"), ("en", "\u00a0 7\u202f000 ", "7000"), ("en", "0.00000000005", "0.0000000001"),
    ("eu", "1.234,56", "1234.56"), ("eu", "1.234", "1234"), ("eu", "12,5", "12.5"), ("eu", "-1.234,5 \u20ac", "-1234.5"),
    ("eu", "1 234,5", "1234.5"), ("eu", "EUR 7", "7"), ("eu", ",75", "0.75"),
]
NULLS = ["", "   ", "NULL", "null", "N/A", "na", "-", "--", "NaN", "none", "\\N", "\u2014"]
UNREADABLE = [
    ("en", "abc"), ("en", "1,2,3"), ("en", "12,34"), ("en", "1.2.3"), ("en", "--5"), ("en", "(-3)"), ("en", "-(3)"),
    ("en", "(3"), ("en", "3)"), ("en", "$$5"), ("en", "$5 USD"), ("en", "5%%"), ("en", "1_000"), ("en", "#REF!"),
    ("en", "#N/A"), ("en", "Infinity"), ("en", "=1+1"), ("en", "1,234,56"), ("en", "12 34"), ("en", "1e400"),
    ("en", "1" + "0" * 21), ("en", "5 apples"), ("eu", "1,234.56"), ("eu", "1.23,4"), ("eu", "1.2"),
]


def parse(con, style: str, text: str, native: str = "false"):
    return con.execute(parse_query("(SELECT ?::VARCHAR AS x)", "x", style, native), [text]).fetchone()


@pytest.fixture(scope="module")
def con():
    connection = duckdb.connect()
    yield connection
    connection.close()


@pytest.mark.parametrize("style,text,value", READABLE)
def test_readable(con, style, text, value):
    found = parse(con, style, text)
    assert found[1] == 0, text
    assert found[0] == Decimal(value), text


@pytest.mark.parametrize("text", NULLS)
def test_null(con, text):
    assert parse(con, "en", text)[:2] == (None, 1)


@pytest.mark.parametrize("style,text", UNREADABLE)
def test_unreadable(con, style, text):
    assert parse(con, style, text)[:2] == (None, 2), text


def test_flags_and_native_values(con):
    assert parse(con, "en", "0.123456789012")[3] is True
    assert parse(con, "en", "0.1000000000000000")[3] is False
    assert parse(con, "en", "12%")[2] is True
    # Numbers that were numbers already ignore the style.
    assert parse(con, "eu", "1.234", "true")[:2] == (Decimal("1.234"), 0)
    assert parse(con, "eu", "nan", "true")[:2] == (None, 2)
    assert parse(con, "eu", "1e+22", "true")[:2] == (None, 2)


@pytest.mark.parametrize("values,delimiter,expected", [
    (["1,234.5", "7"], ",", ("en", "evidence")),
    (["1.234,5", "7"], ";", ("eu", "evidence")),
    (["1,5", "2,25"], ";", ("eu", "evidence")),
    (["1,234", "5,000"], ",", ("en", "assumed")),
    (["1.234", "5.000"], ",", ("en", "assumed")),
    (["1.234", "5.000"], ";", ("eu", "assumed")),
    (["1.5", "2,25", "3.5"], ",", ("en", "mixed")),
    (["1", "2"], ",", ("en", "plain")),
])
def test_auto_style(con, values, delimiter, expected):
    con.execute("CREATE OR REPLACE TABLE s(x VARCHAR)")
    con.executemany("INSERT INTO s VALUES (?)", [[v] for v in values])
    own = resolve_style(con, "s", "x", "false")
    nothing = dict.fromkeys(own, 0)
    assert choose_style(own, nothing, delimiter) == expected


def test_trim_matches_python(con):
    text = WHITESPACE + "a b" + WHITESPACE
    assert con.execute(f"SELECT {trim_sql('?::VARCHAR')}", [text]).fetchone()[0] == text.strip(WHITESPACE) == "a b"


SHAPES = ["5", "-5", "007", "0", "1.5", "1,5", "1.234", "1,234", "0.234", "0,234", "12.345", "12,345",
          "1234.567", "1234,567", "+1.234", "-1,234", "+2.5", "-0,75", "123456789012345.1234567891",
          "1234567890123456", "0.00000000001", " 1.5 ", "1.000.000", "1,000,000", "$1.234", "1.234 EUR",
          "(1,234)", "1.234-", "1.5%", "abc.d", ".", ",", "1.", ",5"]


@pytest.mark.parametrize("style", ["en", "eu"])
def test_plain_numbers_read_the_same_as_the_full_pattern(con, style, monkeypatch):
    from metricroot.engine import numbers

    quick = {text: parse(con, style, text) for text in SHAPES}
    monkeypatch.setitem(numbers._QUICK, style, "never")  # matches no number
    assert quick == {text: parse(con, style, text) for text in SHAPES}


@pytest.mark.parametrize("text", SHAPES)
def test_style_evidence_by_shape_matches_parsing(con, text):
    con.execute("CREATE OR REPLACE TABLE s(x VARCHAR)")
    con.execute("INSERT INTO s VALUES (?)", [text])
    found = resolve_style(con, "s", "x", "false")
    en, eu = parse(con, "en", text), parse(con, "eu", text)
    both = en[1] == 0 and eu[1] == 0 and en[0] != eu[0]
    marked = "," in text or "." in text
    assert found == {"en_only": int(marked and en[1] == 0 and eu[1] != 0),
                     "eu_only": int(marked and eu[1] == 0 and en[1] != 0),
                     "amb_comma": int(both and "," in text), "amb_dot": int(both and "," not in text)}
