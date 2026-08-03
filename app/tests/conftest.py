"""Shared helpers. Everything is written under pytest's temporary folder."""

from __future__ import annotations

import csv
import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from metricroot.engine.compare import compare  # noqa: E402
from metricroot.engine.config import Config, suggest_mapping  # noqa: E402
from metricroot.engine.dataset import import_file  # noqa: E402
from metricroot.engine.explore import Analysis  # noqa: E402


def write_csv(path: Path, header: list[str], rows: list[list], encoding: str = "utf-8", delimiter: str = ",") -> Path:
    with open(path, "w", encoding=encoding, newline="") as handle:
        writer = csv.writer(handle, delimiter=delimiter, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)
    return path


class Run:
    def __init__(self, outcome: dict, analysis: Analysis, earlier, later, config: Config) -> None:
        self.outcome, self.analysis, self.earlier, self.later, self.config = outcome, analysis, earlier, later, config

    def bucket(self, ident: str) -> tuple[int, str]:
        found = next(b for b in self.outcome["buckets"] if b["id"] == ident)
        return found["count"], found["effect"]

    def check(self, ident: str) -> dict | None:
        return next((c for c in self.outcome["checks"] if c["id"] == ident), None)

    def records(self) -> list[tuple]:
        return self.analysis.con.execute(
            "SELECT cls, e_row, l_row, effect, kdisp FROM records ORDER BY rid").fetchall()


@pytest.fixture
def run_files(tmp_path):
    """run_files(earlier, later, keys=[...], metric="revenue" | None, categories=[...], ...)"""
    opened: list[Analysis] = []
    counter = [0]

    def run(earlier_path, later_path, *, keys=("id",), metric="revenue", categories=(), filters=(), mapping=None,
            number_style="auto", tolerance="0.000001", sheets=(None, None), after_classify=None) -> Run:
        counter[0] += 1
        work = tmp_path / f"work{counter[0]}"
        earlier = import_file(earlier_path, work, sheet=sheets[0])
        later = import_file(later_path, work, sheet=sheets[1])
        pairs = {p["earlier"]: p["later"] for p in suggest_mapping(earlier, later)}
        pairs.update(mapping or {})
        config = Config(
            mapping=[{"earlier": n, "later": pairs[n]} for n in earlier.names if n in pairs], keys=list(keys),
            metric_kind="count" if metric is None else "sum", metric_column=metric or "",
            categories=list(categories), filters=[dict(f) for f in filters], number_style=number_style,
            tolerance=tolerance)
        outcome = compare(earlier, later, config, work / "run", after_classify=after_classify)
        analysis = Analysis(work / "run" / "analysis.duckdb")
        opened.append(analysis)
        return Run(outcome, analysis, earlier, later, config)

    yield run
    for analysis in opened:
        analysis.close()
