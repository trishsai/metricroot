"""Every filter operator, on numbers, dates and text."""

from __future__ import annotations

import pytest
from conftest import write_csv

from metricroot.engine.config import filter_type
from metricroot.engine.errors import EngineError

HEADER = ["id", "when", "amount", "name", "revenue"]
ROWS = [["1", "31/01/2026", "5", "Apple", "1"], ["2", "01/02/2026", "1,000", "banana", "2"],
        ["3", "15/02/2026", "-3", "", "4"], ["4", "", "", "Cherry pie", "8"],
        ["5", "28/02/2026", "10", "cherry", "16"]]

# revenue is a power of two per row, so the filtered total names the rows kept
CASES = [
    ("amount", "gt", "5", 2 + 16), ("amount", "ge", "5", 1 + 2 + 16), ("amount", "lt", "5", 4),
    ("amount", "le", "5", 1 + 4), ("amount", "eq", "1,000", 2), ("amount", "eq", "1000.0", 2),
    ("amount", "ne", "5", 2 + 4 + 8 + 16), ("amount", "in", "5, 10", 1 + 16), ("amount", "blank", "", 8),
    ("amount", "not_blank", "", 1 + 2 + 4 + 16),
    ("when", "gt", "2026-02-01", 4 + 16), ("when", "ge", "2026-02-01", 2 + 4 + 16), ("when", "lt", "2026-02-01", 1),
    ("when", "le", "01/02/2026", 1 + 2), ("when", "eq", "2026-02-15", 4), ("when", "blank", "", 8),
    ("when", "ne", "2026-02-15", 1 + 2 + 8 + 16),
    ("name", "eq", "cherry", 16), ("name", "ne", "cherry", 1 + 2 + 4 + 8), ("name", "contains", "CHERRY", 8 + 16),
    ("name", "blank", "", 4), ("name", "not_blank", "", 1 + 2 + 8 + 16), ("name", "in", "Apple, banana", 1 + 2),
    ("revenue", "gt", "3", 4 + 8 + 16),
]


@pytest.mark.parametrize("column,op,value,total", CASES)
def test_operator(tmp_path, run_files, column, op, value, total):
    path = write_csv(tmp_path / "a.csv", HEADER, ROWS)
    run = run_files(path, path, filters=[{"column": column, "op": op, "value": value}])
    assert run.outcome["totals"]["earlier"] == str(total)
    assert run.outcome["totals"]["later"] == str(total)
    assert run.outcome["totals"]["unexplained"] == "0"


def test_filters_combine(tmp_path, run_files):
    path = write_csv(tmp_path / "a.csv", HEADER, ROWS)
    run = run_files(path, path, filters=[{"column": "amount", "op": "gt", "value": "0"},
                                         {"column": "name", "op": "contains", "value": "an"}])
    assert run.outcome["totals"]["earlier"] == "2"


@pytest.mark.parametrize("column,value", [("amount", "lots"), ("when", "next week")])
def test_a_filter_value_that_cannot_be_read_is_refused(tmp_path, run_files, column, value):
    path = write_csv(tmp_path / "a.csv", HEADER, ROWS)
    with pytest.raises(EngineError):
        run_files(path, path, filters=[{"column": column, "op": "gt", "value": value}])


def test_filter_types(tmp_path, run_files):
    path = write_csv(tmp_path / "a.csv", HEADER, ROWS)
    run = run_files(path, path)
    found = {c: filter_type(run.earlier, run.later, run.config, c) for c in HEADER[1:]}
    assert found == {"when": "date", "amount": "number", "name": "text", "revenue": "number"}


def test_a_measure_is_only_suggested_on_good_evidence(tmp_path, run_files):
    from metricroot.engine.config import suggest, suggest_mapping

    def suggested(names):
        path = write_csv(tmp_path / "s.csv", ["id", *names], [[str(i), *(i * 3 for _ in names)] for i in range(1, 30)])
        data = run_files(path, path, metric=None).earlier
        return suggest(data, data, suggest_mapping(data, data))["metricColumn"]

    assert suggested(["weight", "net_revenue"]) == "net_revenue"
    assert suggested(["weight", "OrderAmount"]) == "OrderAmount"
    assert suggested(["weight"]) == "weight"
    assert suggested(["net_elec_imports", "costume_size"]) == ""
