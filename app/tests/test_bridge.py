"""The Qt objects the interface talks to, driven the way QML drives them."""

from __future__ import annotations

import errno
import json
import time
from pathlib import Path

import pytest
from conftest import write_csv
from PySide6.QtCore import QModelIndex, Qt, QUrl
from PySide6.QtGui import QGuiApplication

from metricroot import sample
from metricroot.bridge import create_app_object
from metricroot.bridge.evidence import BLOCK, CACHED_BLOCKS
from metricroot.engine.errors import EngineError

EXPECTED = json.loads(Path(sample.EXPECTED).read_text(encoding="utf-8"))
HEADER = ["id", "region", "revenue"]


@pytest.fixture(scope="session")
def qt():
    yield QGuiApplication.instance() or QGuiApplication(["tests"])


def wait(qt, condition, what="condition", timeout=30.0):
    end = time.monotonic() + timeout
    while True:
        qt.processEvents()
        if condition():
            return
        assert time.monotonic() < end, f"timed out waiting for {what}"
        time.sleep(0.005)


def pump(qt, seconds=0.4):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        qt.processEvents()
        time.sleep(0.005)


@pytest.fixture
def make_app(qt, tmp_path):
    opened = []

    def make(home="home", first_launch=False):
        folder = tmp_path / home
        if not first_launch:
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "settings.json").write_text('{"launched": true}', encoding="utf-8")
        app = create_app_object(folder)
        app.notices = []
        app.notice.connect(lambda *a, app=app: app.notices.append(a))
        opened.append(app)
        return app

    yield make
    for app in opened:
        app.shutdown()


def p(obj, name):
    return obj.property(name)


def library(app) -> list[dict]:
    model = p(app, "library")
    names = {bytes(v).decode(): k for k, v in model.roleNames().items() if k > Qt.ItemDataRole.UserRole}
    return [{n: model.data(model.index(i, 0), r) for n, r in names.items()} for i in range(model.rowCount())]


def parts(app):
    result = p(app, "result")
    return p(app, "setup"), result, p(result, "evidence")


def settled(qt, app):
    _, _, evidence = parts(app)
    pump(qt, 0.05)
    wait(qt, lambda: not p(evidence, "loading") and not app._runner.active("evidence"), "the table")


def cell(evidence, row, column, role=Qt.ItemDataRole.DisplayRole):
    return evidence.data(evidence.index(row, column), role)


def role(evidence, name):
    return next(k for k, v in evidence.roleNames().items() if bytes(v).decode() == name)


def compare_files(qt, app, earlier, later, name="", category=""):
    setup, _, _ = parts(app)
    app.newComparison()
    setup.setFile("earlier", QUrl.fromLocalFile(str(earlier)))
    setup.setFile("later", str(later))
    wait(qt, lambda: p(setup, "canRun"), p(setup, "blockedReason") or "canRun")
    if name:
        setup.setName(name)
    if category and category not in p(setup, "categoryLabels"):
        setup.toggleCategory(next(r["index"] for r in p(setup, "rows") if r["earlier"] == category))
        wait(qt, lambda: p(setup, "canRun"), p(setup, "blockedReason"))
    setup.run()
    wait(qt, lambda: p(app, "page") == "result" and not p(app, "busy"), "the result")


def big_pair(tmp_path, rows=6000, regions=60):
    a = write_csv(tmp_path / "big-earlier.csv", HEADER, [[i, f"r{i % regions:03}", i] for i in range(rows)])
    b = write_csv(tmp_path / "big-later.csv", HEADER, [[i, f"r{i % regions:03}", i * 2 + 1] for i in range(rows)])
    return a, b


# ---------------------------------------------------------------- the sample

def test_first_launch_shows_the_sample(qt, make_app):
    app = make_app(first_launch=True)
    setup, result, evidence = parts(app)
    wait(qt, lambda: p(app, "page") == "result", "the sample")
    summary = p(result, "summary")
    for key in ("name", "metricText", "earlierLabel", "laterLabel", "earlierRowsText", "laterRowsText", "earlier",
                "later", "delta", "earlierText", "laterText", "deltaText", "percentText", "direction", "verdict",
                "verdictTitle", "reasons", "sentence", "unexplained", "unexplainedText", "toleranceText",
                "reconciles", "filtersText", "whenText", "isSample", "runId"):
        assert key in summary, key
    assert summary["earlierText"] == "45,578.10"
    assert summary["laterText"] == "45,924.40"
    assert summary["deltaText"] == "+346.30"
    assert summary["percentText"] == "+0.8%"
    assert summary["direction"] == 1 and summary["reconciles"] and summary["isSample"]
    assert summary["verdict"] == "caution" and summary["metricText"] == "Sum of revenue"
    assert not any(w in summary["sentence"].lower() for w in ("because", "caused", "driven", "due to"))

    bridge = p(result, "bridge")
    assert [b["id"] for b in bridge] == ["new", "removed", "changed", "moved", "uncertain"]
    assert bridge[0]["start"] == pytest.approx(45578.10)
    assert bridge[-1]["end"] == pytest.approx(45924.40)
    for before, after in zip(bridge, bridge[1:]):
        assert after["start"] == pytest.approx(before["end"])
    assert bridge[1]["deltaText"].startswith("\u2212")
    assert [e["text"] for e in p(result, "equation")][0] == "45,578.10"

    assert [d["name"] for d in p(result, "dimensions")] == ["product", "region", "channel"]
    first = p(result, "categories")[0]
    assert first["label"] == EXPECTED["standout"] if "standout" in EXPECTED else "Wool throw"
    assert first["deltaText"] == "\u22124,224.00" and first["isTail"] is False
    assert {s["id"] for s in first["segments"]} >= {"removed"}
    assert all(c["severity"] in ("info", "caution", "critical") for c in p(result, "checks"))
    assert [r["isCurrent"] for r in p(result, "runs")] == [True]

    assert p(evidence, "rowCountTotal") == 41 == evidence.rowCount()
    assert p(evidence, "sumText") == "+346.30" == p(result, "selection")["deltaText"]
    headers = p(evidence, "headers")
    assert len(headers) == evidence.columnCount() == 10
    assert [h["title"] for h in headers][:3] != []
    assert p(evidence, "sortColumn") == 2 and p(evidence, "sortDescending") is True
    for row in range(evidence.rowCount()):
        for column in range(evidence.columnCount()):
            index = evidence.index(row, column)
            assert isinstance(evidence.data(index, role(evidence, "kind")), str)
            assert isinstance(evidence.data(index, role(evidence, "changed")), bool)
            assert isinstance(evidence.data(index, role(evidence, "numeric")), bool)
            assert isinstance(evidence.data(index, role(evidence, "earlierText")), str)
            assert isinstance(evidence.data(index, role(evidence, "laterText")), str)
            assert isinstance(evidence.data(index), str)

    record = evidence.record(0)
    assert set(record) >= {"key", "kind", "kindLabel", "reason", "earlierRow", "laterRow", "fields"}
    assert {"name", "earlier", "later", "changed", "role"} <= set(record["fields"][0])
    assert "\t" in evidence.rowText(0)
    assert evidence.record(10_000) is None and evidence.rowText(-1) == ""
    json.dumps([p(result, n) for n in ("summary", "bridge", "equation", "checks", "categories", "selection", "runs")])

    saved = library(app)
    assert len(saved) == 1 and saved[0]["isSample"] and saved[0]["deltaText"] == "+346.30"
    assert saved[0]["runCount"] == 1 and saved[0]["verdict"] == "caution"
    assert p(app, "currentId") == saved[0]["comparisonId"]
    assert not [n for n in app.notices if n[0] == "error"]


def test_only_the_first_launch_opens_it_by_itself(qt, make_app):
    app = make_app(first_launch=True)
    wait(qt, lambda: p(app, "page") == "result", "the sample")
    app.shutdown()
    again = make_app()
    pump(qt)
    assert p(again, "page") == "welcome" and len(library(again)) == 1
    again.openSample()
    wait(qt, lambda: p(again, "page") == "result", "the saved sample")
    assert len(library(again)) == 1


# --------------------------------------------------------- choosing and running

def test_setup_and_run(qt, make_app):
    app = make_app()
    setup, result, evidence = parts(app)
    app.newComparison()
    assert p(app, "page") == "setup" and not p(setup, "canRun") and "earlier" in p(setup, "blockedReason")
    setup.setFile("earlier", QUrl.fromLocalFile(str(sample.EARLIER)))
    assert p(setup, "earlier")["state"] == "loading", "reading happens in the background"
    assert not p(setup, "canRun")
    setup.setFile("later", str(sample.LATER))
    wait(qt, lambda: p(setup, "canRun") and not p(setup, "preflightBusy"), "setup")

    earlier = p(setup, "earlier")
    assert earlier["state"] == "ready" and earlier["rowCount"] == 180 and earlier["columnCount"] == 8
    assert len(earlier["previewRows"]) == 8 and earlier["error"] is None
    assert {"name", "type", "typeLabel", "nullCount", "nullText", "distinctCount", "distinctApprox", "isUnique",
            "keyScore", "samples"} == set(earlier["columns"][0])
    rows = p(setup, "rows")
    by_name = {r["earlier"]: r for r in rows}
    assert by_name["order_id"]["isKey"] and by_name["revenue"]["isMetric"] and by_name["product"]["isCategory"]
    assert by_name["region"]["later"] == "sales_region" and by_name["region"]["matchKind"] == "guessed"
    assert isinstance(by_name["region"]["earlierSamples"], str)
    assert p(setup, "keyLabel") == "order_id" and p(setup, "metricLabel") == "Sum of revenue"
    assert p(setup, "categoryLabels") == ["product", "region", "channel"]
    assert any("FS-" in c["detail"] or "more than once" in c["title"] for c in p(setup, "checks"))

    ops = setup.filterOps("order_date")
    assert [o["op"] for o in ops][:2] == ["eq", "ne"] and all({"op", "label", "needsValue"} <= set(o) for o in ops)
    setup.addFilter("channel", "in", "Online, Phone")
    assert p(setup, "filters") == [{"column": "channel", "op": "in", "value": "Online, Phone",
                                    "opLabel": "is one of"}]
    setup.addFilter("units", "gt", "plenty")
    assert len(p(setup, "filters")) == 1 and app.notices[-1][0] == "error"
    # Automatic number style: either way of writing a decimal is accepted.
    for value in ("12,5", "12.5"):
        setup.addFilter("units", "gt", value)
        assert p(setup, "filters")[-1]["value"] == value
        setup.removeFilter(1)
    setup.removeFilter(0)

    index = by_name["region"]["index"]
    setup.toggleCategory(index)
    assert p(setup, "categoryLabels") == ["product", "channel"]
    setup.toggleCategory(index)
    setup.toggleKey(by_name["order_id"]["index"])
    assert not p(setup, "canRun") and p(setup, "blockedReason")
    setup.toggleKey(by_name["order_id"]["index"])
    setup.setMapping("region", "")
    assert p(setup, "categoryLabels") == ["product", "channel"]
    setup.setMapping("region", "sales_region")
    setup.toggleCategory({r["earlier"]: r for r in p(setup, "rows")}["region"]["index"])
    setup.setMetricKind("count")
    assert p(setup, "metricLabel") != "Sum of revenue"
    setup.setMetricKind("sum")
    setup.setNumberStyle("1.234,56")
    setup.setNumberStyle("auto")
    assert p(setup, "name") == "fernhill-orders-week-12"
    setup.setName("Week 12")
    wait(qt, lambda: p(setup, "canRun") and not p(setup, "preflightBusy"), "setup again")
    setup.run()
    assert p(app, "busy") and p(app, "busyText")
    wait(qt, lambda: p(app, "page") == "result" and not p(app, "busy"), "the result")
    assert p(result, "summary")["name"] == "Week 12"
    assert p(result, "summary")["deltaText"] == "+346.30"
    assert [r["name"] for r in library(app)] == ["Week 12"]


def test_swap_and_clear(qt, make_app):
    app = make_app()
    setup, _, _ = parts(app)
    app.newComparison()
    setup.setFile("earlier", str(sample.EARLIER))
    setup.setFile("later", str(sample.LATER))
    wait(qt, lambda: p(setup, "canRun"), "setup")
    setup.swapFiles()
    wait(qt, lambda: p(setup, "canRun") and not p(setup, "preflightBusy"), "swapped")
    assert p(setup, "earlier")["rowCount"] == 188
    assert {r["earlier"]: r["later"] for r in p(setup, "rows")}["sales_region"] == "region"
    assert "sales_region" in p(setup, "categoryLabels")
    setup.clearFile("later")
    assert p(setup, "later")["state"] == "empty" and p(setup, "rows") == [] and not p(setup, "canRun")


def test_a_bad_file_is_explained(qt, make_app, tmp_path):
    app = make_app()
    setup, _, _ = parts(app)
    app.newComparison()
    (tmp_path / "old.xlsx").write_bytes(bytes.fromhex("D0CF11E0A1B11AE1") + b"\0" * 600)
    setup.setFile("earlier", str(tmp_path / "old.xlsx"))
    wait(qt, lambda: p(setup, "earlier")["state"] == "error", "the error")
    error = p(setup, "earlier")["error"]
    assert error["title"] and error["detail"] and not p(setup, "canRun")
    assert app.notices[-1][:2] == ("error", error["title"])


def test_the_later_file_wins_when_chosen_twice(qt, make_app, tmp_path):
    app = make_app()
    setup, _, _ = parts(app)
    slow = write_csv(tmp_path / "slow.csv", HEADER, [[i, "N", i] for i in range(200_000)])
    quick = write_csv(tmp_path / "quick.csv", HEADER, [["1", "N", "1"]])
    app.newComparison()
    setup.setFile("earlier", str(slow))
    setup.setFile("earlier", str(quick))
    wait(qt, lambda: p(setup, "earlier")["state"] == "ready", "the file")
    pump(qt, 1.0)
    assert p(setup, "earlier")["fileName"] == "quick.csv" and p(setup, "earlier")["rowCount"] == 1


def test_cancel_leaves_things_as_they_were(qt, make_app, tmp_path):
    app = make_app()
    setup, _, _ = parts(app)
    a, b = big_pair(tmp_path, rows=150_000)
    app.newComparison()
    setup.setFile("earlier", str(a))
    setup.setFile("later", str(b))
    wait(qt, lambda: p(setup, "canRun") and not p(setup, "preflightBusy"), "setup", timeout=90)
    setup.run()
    assert p(app, "busy")
    app.cancel()
    assert not p(app, "busy")
    pump(qt, 2.0)
    assert p(app, "page") == "setup" and library(app) == []
    assert not [n for n in app.notices if n[0] == "error"]


# ------------------------------------------------------------------ evidence

def test_paging_sorting_and_search(qt, make_app, tmp_path):
    app = make_app()
    _, result, evidence = parts(app)
    compare_files(qt, app, *big_pair(tmp_path), category="region")
    total = 6000
    assert evidence.rowCount() == total == p(evidence, "rowCountTotal")
    # Sorted by |effect|: the largest ids come first; both ends are ready at once.
    assert cell(evidence, 0, 0) == "5999" and cell(evidence, total - 1, 0) == "0"
    changed = []
    evidence.dataChanged.connect(lambda a, b, *_: changed.append((a.row(), b.row())))
    assert cell(evidence, 3000, 0) == ""
    assert cell(evidence, 3000, 0, role(evidence, "kind")) == ""
    assert cell(evidence, 3000, 0, role(evidence, "changed")) is False
    wait(qt, lambda: cell(evidence, 3000, 0) != "", "a middle page")
    assert cell(evidence, 3000, 0) == "2999" and any(a <= 3000 <= b for a, b in changed)

    for start in range(0, total, BLOCK):
        wait(qt, lambda: cell(evidence, start, 0) != "", f"page at {start}")
        assert cell(evidence, start, 0) == str(total - 1 - start)
    assert len(evidence._blocks) <= CACHED_BLOCKS
    assert evidence.data(QModelIndex()) is None and evidence.data(evidence.index(total, 0)) is None

    evidence.sortBy(2)
    settled(qt, app)
    assert p(evidence, "sortDescending") is False and cell(evidence, 0, 0) == "0"
    evidence.sortBy(0)
    settled(qt, app)
    assert p(evidence, "sortColumn") == 0 and cell(evidence, 0, 0) == "0"

    evidence.setSearch("r007")
    settled(qt, app)
    assert evidence.rowCount() == 100 and p(evidence, "search") == "r007"
    assert p(evidence, "sumText") == f"+{sum(i + 1 for i in range(total) if i % 60 == 7):,}"
    evidence.setSearch("5")
    evidence.setSearch("59")
    evidence.setSearch("5999")
    settled(qt, app)
    assert evidence.rowCount() == 1 and cell(evidence, 0, 0) == "5999"
    for text in ("%", "_", "'", "\\", "no such thing"):
        evidence.setSearch(text)
        settled(qt, app)
        assert evidence.rowCount() == 0, text
    evidence.setSearch("")
    settled(qt, app)
    assert evidence.rowCount() == total


def test_selections_and_the_tail_of_a_breakdown(qt, make_app, tmp_path):
    app = make_app()
    _, result, evidence = parts(app)
    compare_files(qt, app, *big_pair(tmp_path, rows=600, regions=60), category="region")
    categories = p(result, "categories")
    assert len(categories) == 41 and categories[-1]["isTail"] and not any(c["isTail"] for c in categories[:-1])
    assert categories[-1]["label"] == "20 others"
    assert sum(c["delta"] for c in categories) == pytest.approx(p(result, "summary")["delta"])

    for category in (categories[0], categories[-1]):
        result.select("category", category["key"], "")
        settled(qt, app)
        selection = p(result, "selection")
        assert selection["kind"] == "category" and selection["deltaText"] == category["deltaText"]
        assert p(evidence, "sumText") == category["deltaText"] and selection["sentence"] and selection["title"]
    result.select("category", categories[0]["key"], "changed")
    settled(qt, app)
    assert p(result, "selection")["component"] == "changed" and evidence.rowCount() == 10

    # Only the last of several quick choices may show.
    result.select("class", "new", "")
    result.select("class", "removed", "")
    result.select("class", "changed", "")
    settled(qt, app)
    pump(qt)
    assert p(result, "selection")["id"] == "changed" and evidence.rowCount() == 600
    result.clearSelection()
    settled(qt, app)
    assert p(result, "selection")["kind"] == "all"


def test_check_rows_open(qt, make_app):
    app = make_app()
    _, result, evidence = parts(app)
    app.openSample()
    wait(qt, lambda: p(app, "page") == "result", "the sample")
    check = next(c for c in p(result, "checks") if c["hasRows"])
    result.select("check", check["id"], "")
    settled(qt, app)
    assert p(result, "selection")["kind"] == "check" and evidence.rowCount() >= 1
    result.setDimension(1)
    wait(qt, lambda: p(result, "dimension") == 1, "the dimension")
    assert {c["label"] for c in p(result, "categories")} == {"East", "North", "South", "West"}
    result.setDimension(99)
    assert p(result, "dimension") == 1


def test_the_last_opened_run_wins(qt, make_app, tmp_path):
    app = make_app()
    _, result, evidence = parts(app)
    compare_files(qt, app, *big_pair(tmp_path, rows=300), name="Big")
    first = p(app, "currentId")
    compare_files(qt, app, sample.EARLIER, sample.LATER, name="Small")
    second = p(app, "currentId")
    assert first != second
    for _ in range(3):
        app.openComparison(first)
        app.openComparison(second)
    app.openComparison(first)
    wait(qt, lambda: p(app, "currentId") == first and not p(app, "busy"), "the first one")
    pump(qt, 0.6)
    assert p(result, "summary")["name"] == "Big" and evidence.rowCount() == 300
    app.openRun(first, "0123456789ab")
    wait(qt, lambda: app.notices and app.notices[-1][0] == "error", "the error")
    assert p(result, "summary")["name"] == "Big"


def test_a_missing_analysis_is_rebuilt(qt, make_app, tmp_path):
    app = make_app()
    _, result, _ = parts(app)
    compare_files(qt, app, sample.EARLIER, sample.LATER)
    ident = p(app, "currentId")
    app.newComparison()
    for path in (tmp_path / "home" / "comparisons" / ident / "runs").glob("*/analysis.duckdb"):
        app.shutdown()
        path.unlink()
    again = make_app()
    again.openComparison(ident)
    wait(qt, lambda: p(again, "page") == "result", "the rebuilt run")
    assert p(p(again, "result"), "summary")["deltaText"] == "+346.30"


# ---------------------------------------------------------- reruns and library

def test_rerun_with_the_last_later_file(qt, make_app, tmp_path):
    app = make_app()
    setup, result, _ = parts(app)
    compare_files(qt, app, sample.EARLIER, sample.LATER, name="Orders")
    ident, run_id = p(app, "currentId"), p(result, "summary")["runId"]
    app.rerun(ident)
    assert p(app, "page") == "setup" and p(setup, "canUseLastLater") and p(setup, "name") == "Orders"
    setup.useLastLater()
    setup.setFile("later", str(sample.LATER))
    wait(qt, lambda: p(setup, "canRun"), p(setup, "blockedReason"))
    assert p(setup, "earlier")["fileName"] == Path(sample.LATER).name
    assert p(setup, "categoryLabels") == ["product", "sales_region", "channel"]
    setup.run()
    wait(qt, lambda: p(app, "page") == "result" and not p(app, "busy"), "the second run")
    assert p(app, "currentId") == ident and p(result, "summary")["runId"] != run_id
    assert p(result, "summary")["deltaText"] in ("0.00", "\u00b10.00", "+0.00")
    runs = p(result, "runs")
    assert [r["isCurrent"] for r in runs] == [True, False]
    assert library(app)[0]["runCount"] == 2
    app.openRun(ident, runs[1]["runId"])
    wait(qt, lambda: p(result, "summary")["runId"] == run_id, "the first run")
    assert p(result, "summary")["deltaText"] == "+346.30"


def test_rerunning_the_sample_makes_your_own(qt, make_app, tmp_path):
    app = make_app()
    setup, result, _ = parts(app)
    app.openSample()
    wait(qt, lambda: p(app, "page") == "result", "the sample")
    app.rerun(p(app, "currentId"))
    setup.setFile("earlier", str(sample.EARLIER))
    setup.setFile("later", str(sample.LATER))
    wait(qt, lambda: p(setup, "canRun"), p(setup, "blockedReason"))
    setup.run()
    wait(qt, lambda: p(app, "page") == "result" and not p(app, "busy"), "my run")
    assert sorted(r["isSample"] for r in library(app)) == [False, True]


def test_rename_delete_and_settings(qt, make_app):
    app = make_app()
    _, result, evidence = parts(app)
    compare_files(qt, app, sample.EARLIER, sample.LATER)
    ident = p(app, "currentId")
    app.renameComparison(ident, "  Better name ")
    assert library(app)[0]["name"] == "Better name" and p(result, "summary")["name"] == "Better name"
    app.deleteComparison(ident)
    wait(qt, lambda: library(app) == [], "deletion")
    assert p(app, "currentId") == "" and p(app, "page") == "setup" and evidence.rowCount() == 0
    assert p(result, "summary") == {}

    assert p(app, "settings") == {"theme": "system", "motion": "system", "sidebar": True}
    app.setSetting("theme", "dark")
    app.setSetting("theme", "purple")
    app.setSetting("sidebar", False)
    app.setSetting("nonsense", 1)
    app.shutdown()
    again = make_app(first_launch=True)
    assert p(again, "settings") == {"theme": "dark", "motion": "system", "sidebar": False}
    assert isinstance(p(again, "systemReducedMotion"), bool) and p(again, "version") == "0.1.0"


def test_exports_and_clipboard(qt, make_app, tmp_path):
    app = make_app()
    _, result, _ = parts(app)
    app.openSample()
    wait(qt, lambda: p(app, "page") == "result", "the sample")
    out = tmp_path / "out dir é"
    out.mkdir()
    result.exportReport(QUrl.fromLocalFile(str(out)))
    wait(qt, lambda: app.notices and not p(app, "busy"), "the report")
    kind, title, _, path = app.notices[-1]
    assert kind == "success" and title and Path(path).suffix == ".html" and Path(path).parent == out
    result.select("class", "moved", "")
    settled(qt, app)
    for only, lines in ((True, 4 + 1), (False, 41 + 1)):
        count = len(app.notices)
        result.exportRows(QUrl.fromLocalFile(str(out)).toString(), only)
        wait(qt, lambda: len(app.notices) > count and not p(app, "busy"), "the rows")
        folder = Path(app.notices[-1][3])
        assert app.notices[-1][0] == "success"
        assert len((folder / "records.csv").read_text(encoding="utf-8-sig").strip().splitlines()) == lines
        assert {f.name for f in folder.iterdir() if not f.name.startswith("._")} == {
            "records.csv", "summary.csv", "categories.csv", "manifest.json"}
    result.exportReport(str(tmp_path / "missing folder" / "r.html"))
    wait(qt, lambda: not p(app, "busy") and not app._runner.active("export"), "the export")
    app.copyText("abc\tdef")
    assert QGuiApplication.clipboard().text() == "abc\tdef"


def test_shutdown_tidies_up(qt, make_app, tmp_path):
    app = make_app()
    setup, _, _ = parts(app)
    app.newComparison()
    setup.setFile("earlier", str(sample.EARLIER))
    setup.setFile("later", str(sample.LATER))
    app.shutdown()
    app.shutdown()
    pump(qt, 0.2)
    staging = tmp_path / "home" / "staging"
    assert not staging.exists() or not [f for f in staging.iterdir() if not f.name.startswith("._")]


# The interface (see docs/architecture.md) is written against these names.
SURFACE = {
    "": ("version page busy busyText systemReducedMotion settings library currentId setup result",
         "cancel setSetting revealPath openUrl copyText openComparison deleteComparison renameComparison "
         "newComparison rerun openRun openSample notice"),
    "setup": ("earlier later rows metricKind metricLabel keyLabel categoryLabels numberStyle filters checks "
              "preflightBusy canRun blockedReason name canUseLastLater",
              "setFile clearFile setSheet swapFiles useLastLater setMapping toggleKey setMetricColumn setMetricKind "
              "toggleCategory setNumberStyle addFilter removeFilter filterOps setName run"),
    "result": ("summary checks bridge equation dimensions dimension categories selection runs evidence",
               "setDimension select clearSelection exportReport exportRows"),
    "result.evidence": ("rowCountTotal loading headers sortColumn sortDescending search sumText",
                        "sortBy setSearch record rowText"),
}


def test_every_name_in_the_contract_exists(make_app):
    app = make_app()
    for path, (properties, methods) in SURFACE.items():
        target = app
        for part in filter(None, path.split(".")):
            target = p(target, part)
        meta = target.metaObject()
        for name in properties.split():
            index = meta.indexOfProperty(name)
            assert index >= 0, f"{path}.{name}"
            assert meta.property(index).isConstant() or meta.property(index).hasNotifySignal(), f"{path}.{name}"
        found = {bytes(meta.method(i).name()).decode() for i in range(meta.methodCount())}
        assert set(methods.split()) <= found, f"{path}: {set(methods.split()) - found}"
    model = p(app, "library")
    assert {"comparisonId", "name", "metricText", "deltaText", "delta", "verdict", "whenText", "isSample",
            "runCount"} <= {bytes(v).decode() for v in model.roleNames().values()}


def test_errors_are_put_in_plain_words():
    from metricroot.bridge.payload import explain

    assert explain(OSError(errno.ENOSPC, "full"))[0] == "Not enough disk space"
    assert explain(MemoryError())[0] == "Not enough memory for this"
    assert explain(EngineError("A title", "A detail")) == ("A title", "A detail")
    assert explain(ValueError("x" * 1000))[1].startswith("ValueError: ") and len(explain(ValueError("x" * 1000))[1]) < 320
