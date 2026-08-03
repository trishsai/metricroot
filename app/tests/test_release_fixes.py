"""Problems found while writing the documentation, kept from coming back."""

from __future__ import annotations

from decimal import Decimal

import openpyxl
import pytest
from conftest import write_csv
from metricroot.engine.store import build_manifest
from metricroot.engine import export
from metricroot.engine.explore import OTHERS_KEY, Selection
from metricroot.engine.prepare import filter_values


def test_export_into_an_existing_folder_ignores_macos_companions(tmp_path, monkeypatch, run_files):
    header = ["id", "revenue"]
    run = run_files(write_csv(tmp_path / "a.csv", header, [["A", 1], ["B", 2]]),
                    write_csv(tmp_path / "b.csv", header, [["A", 1], ["B", 5]]))
    real = export.write_summary_csv

    def with_companion(manifest, path):
        real(manifest, path)
        (path.parent / "._summary.csv").write_bytes(b"companion")

    monkeypatch.setattr(export, "write_summary_csv", with_companion)
    out = tmp_path / "out"
    out.mkdir()
    manifest = build_manifest(run.outcome, run.earlier, run.later, run.config, name="N", comparison_id="c",
                              run_id="r", created="2026-03-20T10:00:00Z")
    export.write_csv_folder(run.analysis, manifest, out)
    assert sorted(p.name for p in out.iterdir()) == ["categories.csv", "manifest.json", "records.csv", "summary.csv"]


def test_a_real_workbook_named_xls_opens(tmp_path, run_files):
    for name, value in (("a.xls", 2), ("b.xls", 5)):
        book = openpyxl.Workbook()
        book.active.append(["id", "revenue"])
        book.active.append(["A", value])
        book.save(tmp_path / "book.xlsx")
        (tmp_path / "book.xlsx").rename(tmp_path / name)
    run = run_files(tmp_path / "a.xls", tmp_path / "b.xls")
    assert Decimal(run.bucket("changed")[1]) == 3


@pytest.mark.parametrize("value, number, expected", [
    ("12,5; 13,5", True, ["12,5", "13,5"]), ("12, 13", True, ["12", "13"]), ("a;b, c", False, ["a;b", "c"])])
def test_values_with_decimal_commas(value, number, expected):
    assert filter_values(value, "in", number=number) == expected


def test_the_combined_category_line_opens_its_records(tmp_path, run_files):
    header = ["id", "shop", "revenue"]
    rows = lambda up: [[f"K{i}", f"S{i:02}", 100 + i + up * (i + 1)] for i in range(60)]
    run = run_files(write_csv(tmp_path / "a.csv", header, rows(0)), write_csv(tmp_path / "b.csv", header, rows(1)),
                    categories=["shop"])
    tail = [r for r in run.analysis.category_rows(0) if r["isTail"]][0]
    count, total = run.analysis.selection_summary(Selection("category", OTHERS_KEY, dimension=0))
    assert (count, total) == (20, tail["delta"]) == (20, Decimal(210))
