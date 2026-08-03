"""The bundled sample against ground truth worked out without the engine."""

from __future__ import annotations

import csv
import filecmp
import json
from decimal import Decimal

from metricroot import sample
from metricroot.engine import cli
from metricroot.engine.export import report_html, write_csv_folder
from metricroot.engine.explore import Selection, sentence
from metricroot.sample import make_sample

TRUTH = json.loads(sample.EXPECTED.read_text(encoding="utf-8"))


def run_sample(run_files):
    return run_files(sample.EARLIER, sample.LATER, keys=sample.CONFIG["keys"], metric="revenue",
                     categories=sample.CONFIG["categories"], mapping=sample.CONFIG["mapping"])


def test_generator_is_deterministic(tmp_path):
    truth = make_sample.main(tmp_path)
    for name in (sample.EARLIER.name, sample.LATER.name, sample.EXPECTED.name):
        assert filecmp.cmp(tmp_path / name, sample.FOLDER / name, shallow=False), name
    assert truth == TRUTH


def test_totals_and_classes_match_ground_truth(run_files):
    run = run_sample(run_files)
    totals = run.outcome["totals"]
    assert Decimal(totals["earlier"]) == Decimal(TRUTH["earlierTotal"])
    assert Decimal(totals["later"]) == Decimal(TRUTH["laterTotal"])
    assert Decimal(totals["delta"]) == Decimal(TRUTH["delta"])
    assert Decimal(totals["unexplained"]) == 0
    assert run.outcome["rows"]["earlier"] == TRUTH["earlierRows"]
    assert run.outcome["rows"]["later"] == TRUTH["laterRows"]
    for ident, expected in TRUTH["classes"].items():
        if ident == "unchanged":
            continue
        count, effect = run.bucket(ident)
        assert (count, Decimal(effect)) == (expected["count"], Decimal(expected["effect"])), ident
        ids = {r[4] for r in run.records() if r[0] == ident}
        assert sorted(ids) == expected["ids"], ident


def test_categories_match_ground_truth(run_files):
    run = run_sample(run_files)
    for index, column in enumerate(run.analysis.categories):
        rows = {r["key"]: r for r in run.analysis.category_rows(index, limit=None)}
        assert set(rows) == set(TRUTH["categories"][column])
        for value, expected in TRUTH["categories"][column].items():
            row = rows[value]
            assert row["earlier"] == Decimal(expected["earlier"]), value
            assert row["later"] == Decimal(expected["later"]), value
            assert row["delta"] == Decimal(expected["delta"]), value
            found = {k: v[0] for k, v in row["components"].items()}
            assert found == {k: Decimal(v) for k, v in expected["components"].items()}, value
            assert sum(found.values(), Decimal(0)) == row["delta"]


def test_story(run_files):
    """What the sample is meant to show."""
    run = run_sample(run_files)
    delta = Decimal(run.outcome["totals"]["delta"])
    gross = sum(abs(Decimal(b["effect"])) for b in run.outcome["buckets"])
    assert abs(delta) * 5 < gross
    products = run.analysis.category_rows(0)
    assert products[0]["key"] == "Wool throw" and abs(products[0]["delta"]) > 2 * abs(products[1]["delta"])
    assert run.outcome["verdict"]["level"] == TRUTH["verdict"]
    assert [c["id"] for c in run.outcome["checks"] if c["severity"] != "info"] == ["duplicate_keys_later"]
    text = sentence(run.outcome, "Sum of revenue")
    assert "account for" in text
    assert not any(word in text for word in ("because", "caused", "driven", "due to"))


def test_selections_add_up(run_files):
    run = run_sample(run_files)
    analysis = run.analysis
    assert analysis.selection_summary(Selection())[1] == Decimal(run.outcome["totals"]["delta"])
    for bucket in run.outcome["buckets"]:
        count, total = analysis.selection_summary(Selection("class", bucket["id"]))
        assert (count, total) == (bucket["count"], Decimal(bucket["effect"]))
    for index in range(3):
        for row in analysis.category_rows(index, limit=None):
            count, total = analysis.selection_summary(Selection("category", row["key"], "", index))
            assert (count, total) == (row["count"], row["delta"])
            for component, (effect, number) in row["components"].items():
                assert analysis.selection_summary(Selection("category", row["key"], component, index)) == (
                    number, effect)
    assert analysis.selection_summary(Selection("check", "duplicate_keys_later")) == (3, Decimal("109.60"))


def test_report_and_csv(run_files, tmp_path):
    run = run_sample(run_files)
    from metricroot.engine.store import build_manifest

    manifest = build_manifest(run.outcome, run.earlier, run.later, run.config, name="Sample", comparison_id="c",
                              run_id="r", created="2026-03-20T10:00:00Z")
    report = report_html(run.analysis, manifest)
    for expected in ("verdict verdict--caution", "45,578.10", "45,924.40", "+346.30", "Unexplained", 'class="bridge"',
                     'class="config"', 'class="rules"', 'class="records"', 'class="checks"',
                     run.earlier.meta["sha256"], "fernhill-orders-week-11.csv"):
        assert expected in report, expected
    assert "<script" not in report and "http://" not in report and "https://" not in report

    folder = write_csv_folder(run.analysis, manifest, tmp_path / "rows")
    assert sorted(p.name for p in folder.iterdir()) == [
        "categories.csv", "manifest.json", "records.csv", "summary.csv"]
    assert (folder / "records.csv").read_bytes().startswith(b"\xef\xbb\xbf")
    with open(folder / "records.csv", encoding="utf-8-sig", newline="") as handle:
        records = list(csv.DictReader(handle))
    assert len(records) == run.outcome["affected"] == 41
    assert sum(Decimal(r["effect"]) for r in records) == Decimal(TRUTH["delta"])
    assert {"earlier.region", "later.sales_region", "earlier.order_id", "later.order_id"} <= set(records[0])
    assert any(r["effect"].startswith("-") for r in records)  # real negatives stay numbers

    only = write_csv_folder(run.analysis, manifest, tmp_path / "selected", Selection("class", "moved"))
    with open(only / "records.csv", encoding="utf-8-sig", newline="") as handle:
        assert len(list(csv.DictReader(handle))) == 4


def test_cli_and_rerun(tmp_path, capsys):
    out = tmp_path / "out"
    code = cli.main(["compare", "--earlier", str(sample.EARLIER), "--later", str(sample.LATER), "--key", "order_id",
                     "--metric", "sum:revenue", "--category", "product", "--out", str(out)])
    assert code == 0
    assert {p.name for p in out.iterdir()} == {
        "report.html", "records.csv", "summary.csv", "categories.csv", "manifest.json"}
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["totals"]["delta"] == "346.3"
    assert str(tmp_path.parent) not in (out / "manifest.json").read_text(encoding="utf-8")
    again = ["rerun", "--manifest", str(out / "manifest.json"), "--earlier", str(sample.EARLIER), "--later",
             str(sample.LATER)]
    assert cli.main(again) == 0
    assert "identical" in capsys.readouterr().out
    # The wrong file is refused; an unreliable verdict is a non-zero exit.
    assert cli.main([*again[:-1], str(sample.EARLIER)]) == 2
    other = tmp_path / "other.csv"
    other.write_text("order_id,revenue\nZZ-1,5\n", encoding="utf-8")
    assert cli.main(["compare", "--earlier", str(sample.EARLIER), "--later", str(other), "--key", "order_id",
                     "--metric", "sum:revenue", "--out", str(tmp_path / "bad")]) == 1
