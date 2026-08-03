"""Files that are broken, hostile or merely awkward."""

from __future__ import annotations

import csv
from decimal import Decimal

import openpyxl
import pytest
from conftest import write_csv

from metricroot.engine.config import Config
from metricroot.engine.dataset import import_file
from metricroot.engine.errors import EngineError, ImportProblem
from metricroot.engine.explore import Analysis, Selection
from metricroot.engine.export import report_html, write_csv_folder
from metricroot.engine.store import Store, same_results

H = ["id", "region", "revenue"]


def pair(tmp_path, earlier, later, header=H, **options):
    return (write_csv(tmp_path / "earlier.csv", header, earlier, **options),
            write_csv(tmp_path / "later.csv", header, later, **options))


def read_table(path):
    with open(path, encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.reader(handle))
    return rows[0], rows[1:]


def stored(tmp_path, a, b, *, name="Test", categories=("region",), keys=("id",), metric="revenue"):
    store = Store(tmp_path / "home")
    earlier, later = (import_file(p, tmp_path / "work") for p in (a, b))
    config = Config(mapping=[{"earlier": n, "later": n} for n in earlier.names], keys=list(keys), metric_kind="sum",
                    metric_column=metric, categories=list(categories))
    cid, run_id, manifest = store.run(earlier, later, config, name=name)
    return store, cid, run_id, manifest


# ------------------------------------------------------------------ exports

NASTY = ["=HYPERLINK(\"http://x\")", "+1+cmd|' /C calc'!A0", "@SUM(A1)", "-2+3", "\t=1", "\r=1",
         "<script>alert(1)</script>", "</style><img src=x onerror=alert(1)>"]


def test_exports_neutralise_formulas_and_escape_html(tmp_path):
    columns = ["=id", "<b>region</b>", "revenue"]
    a, b = pair(tmp_path, [[n, n, "-5.50"] for n in NASTY], [[n, n + "x", "-7.25"] for n in NASTY],
                header=columns)
    store, cid, run_id, manifest = stored(tmp_path, a, b, name="<script>boom()</script>",
                                          categories=["<b>region</b>"], keys=["=id"])
    analysis = Analysis(store.analysis_path(cid, run_id))
    try:
        folder = write_csv_folder(analysis, manifest, tmp_path / "out")
        for name in ("records.csv", "categories.csv", "summary.csv"):
            head, rows = read_table(folder / name)
            for cell in head + [c for r in rows for c in r]:
                if cell[:1] in ("=", "+", "@", "\t", "\r", "-"):
                    float(cell)  # only real numbers may start like this
        head, rows = read_table(folder / "records.csv")
        # "\t=1" and "\r=1" trim to the same key, so their four rows are listed one by one.
        assert len(rows) == len(NASTY) + 2
        moved = [r[head.index("effect")] for r in rows if r[1] != "Uncertain"]
        assert moved == ["-1.75"] * 6, "negative numbers are left as numbers"
        page = report_html(analysis, manifest)
    finally:
        analysis.close()
    lowered = page.lower()
    assert "<script" not in lowered
    assert "<img" not in lowered
    assert "<b>region</b>" not in page
    assert "&lt;script&gt;boom()&lt;/script&gt;" in page
    assert "http://" not in lowered.replace("http://x", "")


# ------------------------------------------------------------- column names

@pytest.mark.parametrize("names", [
    ['id', 'Region', 'region'],
    ['id"', "it's; DROP TABLE records;--", 'Prix (€) "net"'],
    ["ключ", "région / zone", "收入"],
    ["id", "id_2", "id"],
    ["c0", "__row", "m"],
])
def test_awkward_column_names(tmp_path, run_files, names):
    a, b = pair(tmp_path, [["1", "N", "5"], ["2", "S", "6"]], [["1", "N", "8"], ["3", "S", "1"]], header=names)
    earlier = import_file(a, tmp_path / "probe")
    key, category, metric = earlier.names
    assert len({key, category, metric}) == 3
    run = run_files(a, b, keys=[key], metric=metric, categories=[category], mapping={n: n for n in earlier.names},
                    filters=[{"column": category, "op": "ne", "value": "zzz"}])
    assert run.outcome["totals"] | {"tolerance": ""} == {
        "earlier": "11", "later": "9", "delta": "-2", "unexplained": "0", "tolerance": ""}
    assert run.analysis.open_view(Selection("all"))[0] == 3
    assert run.analysis.record(run.analysis.rows(0, 1)[0])["fields"]


# ------------------------------------------------------- files that can't be read

OLE = bytes.fromhex("D0CF11E0A1B11AE1")


@pytest.mark.parametrize("name,content,title", [
    ("e.csv", b"", "empty"),
    ("e.xlsx", OLE + b"\0" * 600, "xls"),
    ("e.xls", OLE + b"\0" * 600, "xls"),
    ("locked.xlsx", OLE + b"\0" * 504 + "EncryptedPackage".encode("utf-16-le") + b"\0" * 64, "password"),
    ("page.xls", b"<html><table><tr><td>1</td></tr></table></html>", "html"),
    ("doc.csv", b"%PDF-1.7\n", "pdf"),
    ("data.json", b'{"a": 1}', "json"),
    ("text.xlsx", b"id,revenue\n1,2\n", "xlsx"),
    ("bin.csv", bytes(range(256)) * 20, ""),
    ("cut.parquet", b"PAR1" + b"\0" * 40, ""),
    ("cut.xlsx", b"PK\x03\x04" + b"\0" * 80, ""),
    ("blank.csv", b"\n\n\n", ""),
    ("~$book.xlsx", b"\x05user" + b" " * 100, ""),
])
def test_unreadable_files_explain_themselves(tmp_path, name, content, title):
    path = tmp_path / name
    path.write_bytes(content)
    with pytest.raises(ImportProblem) as caught:
        import_file(path, tmp_path / "work")
    assert caught.value.title and caught.value.detail
    assert title in (caught.value.title + " " + caught.value.detail).lower()
    assert "Traceback" not in caught.value.detail


def test_missing_and_folder(tmp_path):
    for path in (tmp_path / "nope.csv", tmp_path):
        with pytest.raises(EngineError):
            import_file(path, tmp_path / "work")


def test_header_only_is_refused(tmp_path):
    path = write_csv(tmp_path / "a.csv", H, [])
    with pytest.raises(ImportProblem) as caught:
        import_file(path, tmp_path / "work")
    assert "no rows" in caught.value.title


# ------------------------------------------------------- encodings and dialects

def test_utf16_semicolon_and_european_numbers(tmp_path, run_files):
    header = ["id", "region", "revenue"]
    a = write_csv(tmp_path / "a.csv", header, [["001", "Zürich", "1.234,50"], ["002", "Genève", "0,75"]],
                  encoding="utf-16", delimiter=";")
    b = write_csv(tmp_path / "b.csv", header, [["001", "Zürich", "2.000,00"], ["002", "Genève", "0,75"]],
                  delimiter=";")
    run = run_files(a, b, categories=["region"])
    assert run.outcome["totals"]["earlier"] == "1235.25"
    assert run.outcome["totals"]["later"] == "2000.75"
    assert run.outcome["numberStyles"]
    assert run.earlier.meta["encoding"].upper().startswith("UTF-16")
    assert run.earlier.meta["delimiter"] == ";"
    assert [r[4] for r in run.records()] == ["001", "002"]


def test_latin1_fallback_is_reported(tmp_path, run_files):
    a, b = pair(tmp_path, [["1", "Zürich", "1"]], [["1", "Zürich", "2"]], encoding="cp1252")
    run = run_files(a, b, categories=["region"])
    assert run.check("encoding_earlier")
    assert run.analysis.category_rows(0, limit=None)[0]["key"] == "Zürich"


def test_leading_zeros_keep_keys_apart(tmp_path, run_files):
    a, b = pair(tmp_path, [["00123", "N", "1"], ["123", "N", "2"]], [["00123", "N", "1"], ["123", "N", "5"]])
    run = run_files(a, b)
    assert run.bucket("changed") == (1, "3")
    assert run.check("duplicate_keys_earlier") is None


def test_rejected_lines_are_counted_and_openable(tmp_path, run_files):
    good = "".join(f"{i},N,{i}\n" for i in range(1, 41))
    a, b = tmp_path / "a.csv", tmp_path / "b.csv"
    a.write_text("id,region,revenue\n" + good, encoding="utf-8")
    b.write_text("id,region,revenue\n" + good + '41,"N"x,9\n42,N,7,surplus\n', encoding="utf-8")
    run = run_files(a, b)
    check = run.check("rejected_later")
    assert check["count"] == 2 and check["severity"] == "caution"
    assert check["selection"]
    count, _ = run.analysis.open_view(Selection("check", "rejected_later"))
    assert count == 2
    found = sorted(run.analysis.record(r)["laterRow"] for r in run.analysis.rows(0, 2))
    assert [str(n) for n in found] == ["42", "43"]
    assert run.outcome["verdict"]["level"] == "caution"


def test_preamble_blank_and_multiline_rows(tmp_path, run_files):
    text = 'Sales export\nPrinted today\n\nid,region,revenue\n1,"North\nWest",2\n\n2,South,3\n'
    a = tmp_path / "a.csv"
    a.write_text(text, encoding="utf-8")
    run = run_files(a, a, categories=["region"])
    assert run.outcome["totals"]["earlier"] == "5"
    for ident in ("preamble_earlier", "blank_rows_earlier", "multiline_earlier", "identical_files"):
        assert run.check(ident), ident


def test_very_long_field_is_rejected_not_fatal(tmp_path):
    a = tmp_path / "a.csv"
    a.write_text("id,note\n1,ok\n2," + "x" * (2 << 20) + "\n3,ok\n", encoding="utf-8")
    data = import_file(a, tmp_path / "work")
    assert data.meta["rowCount"] + data.meta["notes"]["rejected"] >= 2
    assert data.meta["notes"]["rejected"] >= 1


# ---------------------------------------------------------------------- xlsx

def test_xlsx_title_rows_errors_and_formulas(tmp_path, run_files):
    def book(path, third):
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(["Fernhill Supply weekly export"])
        ws.append([])
        ws.append(["id", "region", "revenue"])
        ws.append([1.0, "N", 5])
        ws.append([2, "S", "#REF!"])
        ws.append([3, "S", third])
        ws.append([])
        wb.save(path)
        return path

    a = book(tmp_path / "a.xlsx", 7)
    b = book(tmp_path / "b.xlsx", "=A4+1")
    run = run_files(a, b, categories=["region"])
    assert run.earlier.meta["headerRow"] == 3
    assert run.earlier.meta["rowCount"] == 3
    assert run.check("preamble_earlier")
    assert run.check("error_cells_earlier")["count"] >= 1
    assert run.check("uncalculated_later")["count"] == 1
    assert run.bucket("uncertain")[0] == 2
    assert run.outcome["totals"]["earlier"] == "12"
    assert run.outcome["totals"]["later"] == "5"
    assert run.outcome["totals"]["unexplained"] == "0"
    rows = {r[4]: (r[1], r[2]) for r in run.records()}
    assert rows["1"] == (4, 4), "rows are numbered as in the sheet, and 1.0 is the key 1"


def test_xlsx_sheet_choice(tmp_path):
    wb = openpyxl.Workbook()
    wb.active.title = "Notes"
    wb.active.append(["a"])
    wb.create_sheet("Data").append(["id", "revenue"])
    wb["Data"].append([1, 2])
    path = tmp_path / "two.xlsx"
    wb.save(path)
    chosen = import_file(path, tmp_path / "work", sheet="Data")
    assert chosen.meta["sheets"] == ["Notes", "Data"]
    assert chosen.names == ["id", "revenue"] and chosen.meta["rowCount"] == 1
    with pytest.raises(EngineError):
        import_file(path, tmp_path / "work", sheet="Gone")


# -------------------------------------------------------------- data quality

def test_keys_duplicates_and_nulls(tmp_path, run_files):
    a, b = pair(tmp_path, [["1", "N", "1"], ["1", "N", "2"], ["", "N", "4"], ["2", "N", "8"]],
                [["1", "N", "16"], ["N/A", "N", "32"], ["2", "N", "8"]])
    run = run_files(a, b, categories=["region"])
    assert run.check("duplicate_keys_earlier")["count"] == 2
    assert run.check("null_keys_earlier")["count"] == 1
    assert run.check("null_keys_later")["count"] == 1
    assert run.bucket("uncertain") == (5, "41")
    assert run.outcome["totals"]["unexplained"] == "0"
    count, total = run.analysis.open_view(Selection("check", "duplicate_keys_earlier"))
    assert count >= 2


def test_unit_change(tmp_path, run_files):
    a, b = pair(tmp_path, [[i, "N", i * 3 + 1] for i in range(20)], [[i, "N", (i * 3 + 1) * 100] for i in range(20)])
    run = run_files(a, b)
    check = run.check("unit_change")
    assert check["severity"] == "critical"
    assert "100" in check["title"] + check["detail"]
    assert run.outcome["verdict"]["level"] == "unreliable"


@pytest.mark.parametrize("damage", [
    "DELETE FROM records WHERE kdisp = '2'",
    "INSERT INTO records SELECT * FROM records WHERE kdisp = '2'",
    "UPDATE records SET effect = effect + 0.01 WHERE kdisp = '2'",
])
def test_a_damaged_join_cannot_reconcile(tmp_path, run_files, damage):
    a, b = pair(tmp_path, [["1", "N", "1"], ["2", "N", "2"]], [["1", "N", "1"], ["2", "S", "5"]])
    run = run_files(a, b, categories=["region"], after_classify=lambda con: con.execute(damage))
    assert Decimal(run.outcome["totals"]["unexplained"]) != 0
    assert run.outcome["totals"]["later"] == "6", "totals come from the files, not the join"
    assert not run.outcome["reconciles"]
    assert run.outcome["verdict"]["level"] == "unreliable"
    assert run.check("unexplained")["severity"] == "critical"


def test_tolerance_is_respected(tmp_path, run_files):
    a, b = pair(tmp_path, [["1", "N", "1"]], [["1", "N", "2"]])

    def nudge(con):
        con.execute("UPDATE records SET effect = effect + 0.004")

    assert run_files(a, b, tolerance="0.005", after_classify=nudge).outcome["reconciles"]
    assert not run_files(a, b, tolerance="0.001", after_classify=nudge).outcome["reconciles"]


def test_filters_split_entered_and_left(tmp_path, run_files):
    header = ["id", "status", "revenue"]
    a, b = pair(tmp_path, [["1", "open", "10"], ["2", "paid", "20"], ["3", "open", "40"], ["4", "paid", "80"]],
                [["1", "paid", "11"], ["2", "open", "21"], ["3", "open", "45"], ["5", "open", "1"]],
                header=header)
    run = run_files(a, b, filters=[{"column": "status", "op": "eq", "value": "paid"}])
    assert run.bucket("entered_filter") == (1, "11")
    assert run.bucket("left_filter") == (1, "-20")
    assert run.bucket("removed") == (1, "-80")
    assert run.bucket("new") == (0, "0")
    assert run.outcome["totals"]["earlier"] == "100"
    assert run.outcome["totals"]["later"] == "11"


# ------------------------------------------------------------------- re-running

def test_rebuild_and_rerun_give_identical_results(tmp_path):
    a, b = pair(tmp_path, [[i, "N" if i % 2 else "S", i] for i in range(50)],
                [[i, "N" if i % 3 else "S", i * (2 if i % 5 == 0 else 1)] for i in range(5, 60)])
    store, cid, run_id, manifest = stored(tmp_path, a, b)
    a.unlink()
    b.unlink()
    store.analysis_path(cid, run_id).unlink()
    again = store.rebuild(cid, run_id)
    assert same_results(manifest, again) == []
    assert store.analysis_path(cid, run_id).is_file()
    assert str(tmp_path) not in (store.run_dir(cid, run_id) / "manifest.json").read_text(encoding="utf-8")
    for side in ("earlier", "later"):
        snapshot = store.snapshot_path(cid, manifest["files"][side])
        assert not snapshot.stat().st_mode & 0o222, "stored copies are read-only"


def test_a_changed_snapshot_is_refused(tmp_path):
    a, b = pair(tmp_path, [["1", "N", "1"]], [["1", "N", "2"]])
    store, cid, run_id, manifest = stored(tmp_path, a, b)
    snapshot = store.snapshot_path(cid, manifest["files"]["later"])
    snapshot.chmod(0o644)
    snapshot.write_text("id,region,revenue\n1,N,3\n", encoding="utf-8")
    with pytest.raises(EngineError):
        store.rebuild(cid, run_id)


@pytest.mark.parametrize("bad", ["..", "../x", "a/b", "", "A" * 80])
def test_ids_cannot_leave_the_store(tmp_path, bad):
    store = Store(tmp_path / "home")
    with pytest.raises(EngineError):
        store.delete(bad)


def test_missing_mapped_column(tmp_path):
    a = write_csv(tmp_path / "a.csv", H, [["1", "N", "1"]])
    b = write_csv(tmp_path / "b.csv", ["id", "revenue"], [["1", "2"]])
    earlier, later = (import_file(p, tmp_path / "work") for p in (a, b))
    config = Config(mapping=[{"earlier": "id", "later": "id"}, {"earlier": "revenue", "later": "revenue"}],
                    keys=["id"], metric_kind="sum", metric_column="revenue", categories=["region"])
    assert config.problem(earlier, later)
    with pytest.raises(EngineError):
        Store(tmp_path / "home").run(earlier, later, config, name="x")
    assert not list((tmp_path / "home" / "comparisons").iterdir()), "nothing half-made is left behind"
