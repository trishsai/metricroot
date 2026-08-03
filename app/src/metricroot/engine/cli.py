"""Command line: run a comparison, or repeat one from its manifest.

Exit status: 0 the verdict is "reliable" or "caution", 1 it is "unreliable"
(or a rerun gave different results), 2 the comparison could not be run.
"""

from __future__ import annotations

import argparse
import sys
import tempfile
from decimal import Decimal
from pathlib import Path

from .compare import ANALYSIS_NAME, compare
from .config import Config, DEFAULT_TOLERANCE, FILTER_OPS, suggest_mapping
from .dataset import import_file
from .db import Job
from .errors import EngineError
from .explore import Analysis, sentence
from .export import write_csv_folder, write_report
from .fmt import number, signed
from .store import build_manifest, import_recorded, new_id, now, read_json, same_results, write_json


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m metricroot.engine", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("compare", help="compare two files")
    run.add_argument("--earlier", required=True)
    run.add_argument("--later", required=True)
    run.add_argument("--key", action="append", required=True, help="column that identifies a record; repeatable")
    run.add_argument("--metric", required=True, help="sum:COLUMN or count")
    run.add_argument("--category", action="append", default=[], help="repeatable")
    run.add_argument("--map", action="append", default=[], metavar="EARLIER=LATER", help="pair renamed columns")
    run.add_argument("--filter", action="append", default=[], metavar="COLUMN:OP[:VALUE]",
                     help="OP is one of " + ", ".join(o for o, _, _ in FILTER_OPS))
    run.add_argument("--number-style", default="auto", choices=("auto", "1,234.56", "1.234,56"))
    run.add_argument("--tolerance", default=DEFAULT_TOLERANCE)
    run.add_argument("--sheet-earlier")
    run.add_argument("--sheet-later")
    run.add_argument("--name", default="Comparison")
    run.add_argument("--out", required=True, help="folder for report.html, the CSV files and manifest.json")
    again = commands.add_parser("rerun", help="repeat a comparison and check the results match")
    again.add_argument("--manifest", required=True)
    again.add_argument("--earlier", required=True)
    again.add_argument("--later", required=True)
    again.add_argument("--out", help="also write the report and CSV files here")
    return parser


def _metric(text: str) -> tuple[str, str]:
    if text == "count":
        return "count", ""
    kind, _, column = text.partition(":")
    if kind != "sum" or not column:
        raise EngineError("Unknown measure", "Use --metric sum:COLUMN or --metric count.")
    return "sum", column


def _finish(manifest: dict, run_dir: Path, out: Path | None) -> None:
    if out:
        analysis = Analysis(run_dir / ANALYSIS_NAME)
        try:
            out.mkdir(parents=True, exist_ok=True)
            write_csv_folder(analysis, manifest, out)
            write_report(analysis, manifest, out / "report.html")
        finally:
            analysis.close()
    places = manifest["decimals"]
    totals = manifest["totals"]
    print(f"{manifest['verdict']['title']}")
    for reason in manifest["verdict"]["reasons"]:
        print(f"  {reason}")
    print(f"Earlier {number(Decimal(totals['earlier']), places)}  Later {number(Decimal(totals['later']), places)}"
          f"  Change {signed(Decimal(totals['delta']), places)}")
    for bucket in manifest["buckets"]:
        if bucket["count"]:
            print(f"  {bucket['id']:<15} {bucket['count']:>9,}  {signed(Decimal(bucket['effect']), places)}")
    print(f"  {'unexplained':<15} {'':>9}  {signed(Decimal(totals['unexplained']), places)}")
    metric = manifest["config"]["metric"]
    print(sentence(manifest, "Count of records" if metric["kind"] == "count" else f"Sum of {metric['column']}"))


def _compare(args, work: Path) -> int:
    job = Job()
    earlier = import_file(args.earlier, work, sheet=args.sheet_earlier, job=job)
    later = import_file(args.later, work, sheet=args.sheet_later, job=job)
    mapping = {p["earlier"]: p["later"] for p in suggest_mapping(earlier, later, job)}
    for pair in args.map:
        left, sep, right = pair.partition("=")
        if not sep or earlier.column(left) is None or later.column(right) is None:
            raise EngineError("Unknown column in --map", pair)
        mapping = {k: v for k, v in mapping.items() if v != right}
        mapping[left] = right
    kind, column = _metric(args.metric)
    filters = []
    for text in args.filter:
        name, _, rest = text.partition(":")
        op, _, value = rest.partition(":")
        if op not in {o for o, _, _ in FILTER_OPS} or earlier.column(name) is None:
            raise EngineError("Unreadable --filter", text)
        filters.append({"column": name, "op": op, "value": value})
    config = Config(
        mapping=[{"earlier": n, "later": mapping[n]} for n in earlier.names if n in mapping], keys=args.key,
        metric_kind=kind, metric_column=column, categories=args.category, filters=filters,
        number_style=args.number_style, tolerance=args.tolerance)
    run_dir = work / "run"
    outcome = compare(earlier, later, config, run_dir, job)
    manifest = build_manifest(outcome, earlier, later, config, name=args.name, comparison_id=new_id(),
                              run_id=new_id(), created=now())
    out = Path(args.out)
    _finish(manifest, run_dir, out)
    write_json(out / "manifest.json", manifest)
    print(f"Written to {out}")
    return 1 if manifest["verdict"]["level"] == "unreliable" else 0


def _rerun(args, work: Path) -> int:
    recorded = read_json(Path(args.manifest))
    if not recorded:
        raise EngineError("That manifest can’t be read", args.manifest)
    sides = {}
    for side in ("earlier", "later"):
        meta = dict(recorded["files"][side])
        path = Path(getattr(args, side))
        meta["fileName"] = path.name
        sides[side] = import_recorded(path, meta, work, require_hash=False)
        if sides[side].meta["sha256"] != recorded["files"][side]["sha256"]:
            raise EngineError(f"The {side} file is not the one in the manifest",
                              "Its SHA-256 fingerprint differs, so the results cannot be reproduced from it.")
    config = Config.from_dict(recorded["config"])
    run_dir = work / "run"
    outcome = compare(sides["earlier"], sides["later"], config, run_dir)
    manifest = {**recorded, **outcome}
    _finish(manifest, run_dir, Path(args.out) if args.out else None)
    different = same_results(recorded, outcome)
    if different:
        print("Results DIFFER from the manifest in: " + ", ".join(different))
        return 1
    print("Results are identical to the manifest.")
    return 1 if outcome["verdict"]["level"] == "unreliable" else 0


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    with tempfile.TemporaryDirectory(prefix="metricroot-cli-", ignore_cleanup_errors=True) as work:
        try:
            return (_compare if args.command == "compare" else _rerun)(args, Path(work))
        except EngineError as error:
            print(f"{error.title}. {error.detail}", file=sys.stderr)
            return 2
        except OSError as error:
            print(f"Could not read or write a file: {error.strerror or error}", file=sys.stderr)
            return 2
