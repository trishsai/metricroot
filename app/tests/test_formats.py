"""The same data as CSV, Parquet and xlsx must give identical answers."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal

import duckdb
import openpyxl
import pytest
from conftest import write_csv

HEADER = ["id", "when", "region", "units", "revenue", "active"]


def data(later: bool):
    rows = []
    for i in range(60):
        rows.append([1000 + i, dt.date(2026, 1, 1) + dt.timedelta(days=i), ["North", "South", "Zürich"][i % 3],
                     i % 7, round(0.1 * i + 0.2, 2), i % 2 == 0])
    rows[5][4] = None
    rows[6][4] = -12.75
    rows[7][2] = None
    if later:
        del rows[10:14]
        rows[2][4] = 99.99
        rows[3][2] = "East"
        rows[5][4] = 0.0
        rows += [[2000, dt.date(2026, 3, 2), "East", 3, 0.3, True], [2001, dt.date(2026, 3, 3), "North", 1, 1e6, False]]
        rows.append(list(rows[20]))
    return rows


def as_csv(path, rows):
    def text(v):
        if v is None:
            return ""
        if isinstance(v, bool):
            return "TRUE" if v else "FALSE"
        if isinstance(v, float):
            return str(int(v)) if v.is_integer() else repr(v)
        return str(v)

    return write_csv(path, HEADER, [[text(v) for v in r] for r in rows])


def as_xlsx(path, rows):
    book = openpyxl.Workbook()
    book.active.append(HEADER)
    for row in rows:
        book.active.append(row)
    book.save(path)
    return path


def as_parquet(path, rows, key_type="BIGINT", money="DOUBLE"):
    con = duckdb.connect()
    con.execute(f'CREATE TABLE t(id {key_type}, "when" DATE, region VARCHAR, units INTEGER, revenue {money}, '
                "active BOOLEAN)")
    con.executemany("INSERT INTO t VALUES (?, ?, ?, ?, ?, ?)", rows)
    con.execute(f"COPY t TO '{path}' (FORMAT parquet)")
    con.close()
    return path


def signature(run):
    # CSV and xlsx number rows like a spreadsheet (header is row 1); Parquet has no header row.
    first_e, first_l = (0 if d.meta["format"] == "Parquet" else 1 for d in (run.earlier, run.later))
    records = sorted(((cls, e and e - first_e, l and l - first_l, effect, key)
                      for cls, e, l, effect, key in run.records()), key=str)
    cats = [[(r["key"], r["earlier"], r["later"], r["delta"], sorted(r["components"].items()))
             for r in run.analysis.category_rows(i, limit=None)] for i in range(len(run.analysis.categories))]
    return (run.outcome["totals"], run.outcome["buckets"], run.outcome["decimals"], records, cats,
            run.outcome["verdict"]["level"])


WRITERS = {
    "csv": (as_csv, {}),
    "xlsx": (as_xlsx, {}),
    "parquet": (as_parquet, {}),
    "parquet-float-keys": (as_parquet, {"key_type": "DOUBLE"}),
    "parquet-decimal": (as_parquet, {"key_type": "DECIMAL(10,2)", "money": "DECIMAL(18,4)"}),
}
SUFFIX = {"csv": "csv", "xlsx": "xlsx", "parquet": "parquet", "parquet-float-keys": "parquet",
          "parquet-decimal": "parquet"}


def build(tmp_path, kind, later):
    writer, options = WRITERS[kind]
    return writer(tmp_path / f"{'later' if later else 'earlier'}-{kind}.{SUFFIX[kind]}", data(later), **options)


FILTERS = [{"column": "when", "op": "lt", "value": "2026-02-20"}, {"column": "units", "op": "le", "value": "5"},
           {"column": "active", "op": "in", "value": "TRUE, FALSE"}]


@pytest.mark.parametrize("filters", [[], FILTERS], ids=["all", "filtered"])
def test_every_format_and_mix_gives_the_same_answer(tmp_path, run_files, filters):
    def run(a, b):
        return run_files(build(tmp_path, a, False), build(tmp_path, b, True), categories=["region"],
                         filters=filters)

    base = signature(run("csv", "csv"))
    assert Decimal(base[0]["unexplained"]) == 0
    for a, b in [("xlsx", "xlsx"), ("parquet", "parquet"), ("csv", "xlsx"), ("xlsx", "parquet"),
                 ("csv", "parquet-float-keys"), ("parquet-float-keys", "xlsx"), ("parquet-decimal", "csv")]:
        assert signature(run(a, b)) == base, (a, b)


def test_count_metric_and_composite_keys(tmp_path, run_files):
    a, b = build(tmp_path, "csv", False), build(tmp_path, "xlsx", True)
    run = run_files(a, b, metric=None, keys=["id", "when"], categories=["region"])
    assert run.outcome["totals"]["earlier"] == "60"
    assert run.outcome["totals"]["later"] == str(len(data(True)))
    assert run.outcome["totals"]["unexplained"] == "0"
    assert run.outcome["decimals"] == 0
    assert run.bucket("new") == (2, "2")
    assert run.bucket("removed") == (4, "-4")


def test_parquet_nan_and_infinity_are_unreadable(tmp_path, run_files):
    con = duckdb.connect()
    path = tmp_path / "f.parquet"
    con.execute(f"COPY (SELECT * FROM (VALUES (1, 'nan'::DOUBLE), (2, 'inf'::DOUBLE), (3, 1e22), (4, 5.5), "
                f"(5, NULL), (6, 2.0), (7, 2.0), (8, 2.0)) t(id, revenue)) TO '{path}' (FORMAT parquet)")
    con.close()
    run = run_files(path, path)
    assert run.check("unreadable_earlier")["count"] == 3
    assert run.bucket("uncertain")[0] == 3
    assert run.outcome["totals"]["earlier"] == "11.5"
    assert run.check("identical_files") is not None
