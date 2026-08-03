"""report.html and the CSV folder."""

from __future__ import annotations

import csv
import html
import json
import os
import re
import shutil
import uuid
from decimal import Decimal
from pathlib import Path

from .compare import COMPONENTS
from .config import op_label
from .db import Job
from .explore import (CLASS_LABELS, COMPONENT_LABELS, TOP_CATEGORIES, Analysis, Selection, category_label,
                      sentence)
from .fmt import number, percent, plain, signed
from .verdict import RULES

REPORT_RECORDS = 200
PAGE = 20_000
_NUMBER = re.compile(r"[+\-]?(\d+|\d{1,3}(,\d{3})+)(\.\d+)?([eE][+\-]?\d+)?%?")
_DANGEROUS = ("=", "+", "-", "@", "\t", "\r", "\n")

_FALLBACK_CSS = """
body { font: 14px/1.45 system-ui, sans-serif; margin: 2rem auto; max-width: 60rem; padding: 0 1rem; }
table { border-collapse: collapse; margin: 0.5rem 0 1.5rem; }
th, td { border-bottom: 1px solid #ccc; padding: 0.25rem 0.6rem; text-align: left; vertical-align: top; }
.num { text-align: right; font-variant-numeric: tabular-nums; }
.verdict { border: 2px solid; padding: 0.5rem 1rem; }
"""


def neutralise(value) -> str:
    """Stop a spreadsheet from running a cell as a formula. Real numbers are left alone."""
    text = "" if value is None else str(value)
    if text.startswith(_DANGEROUS) and not _NUMBER.fullmatch(text):
        return "'" + text
    return text


def stylesheet() -> str:
    path = Path(__file__).resolve().parent.parent / "assets" / "report.css"
    try:
        return path.read_text(encoding="utf-8").replace("</", "<\\/")
    except OSError:
        return _FALLBACK_CSS


def safe_name(name: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', " ", name).strip(" .")
    return cleaned[:80] or "comparison"


def unused_path(path: Path) -> Path:
    if not path.exists():
        return path
    number_ = 2
    while True:
        other = path.with_name(f"{path.stem} {number_}{path.suffix}")
        if not other.exists():
            return other
        number_ += 1


def _machine(value, places: int) -> str:
    """Fixed decimals, ASCII minus and no grouping, so a spreadsheet reads it as a number."""
    return number(value, places).replace(",", "").replace("\u2212", "-")


def _writer(handle):
    out = csv.writer(handle, lineterminator="\r\n")

    def write(row):
        out.writerow([neutralise(v) for v in row])

    return write


def _open_csv(path: Path):
    return open(path, "w", encoding="utf-8-sig", newline="")


def write_records_csv(analysis: Analysis, path: Path, selection: Selection, job: Job) -> int:
    count, _ = analysis.open_view(selection)
    pairs = analysis.pairs
    header = ["key", "class", "reason", "earlier_row", "later_row", "earlier_value", "later_value", "effect"]
    for pair in pairs:
        header += [f"earlier.{pair['earlier']['name']}", f"later.{pair['later']['name']}"]
    with _open_csv(path) as handle:
        write = _writer(handle)
        write(header)
        for start in range(0, count, PAGE):
            job.check()
            for row in analysis.rows(start, PAGE):
                rejected = row["cls"] == "rejected"
                values = []
                for side in ("e", "l"):
                    if row[f"{side}_row"] is None or rejected:
                        values.append("")
                    elif row[f"{side}_st"] == 0:
                        values.append(_machine(row[f"{side}_m"], analysis.places))
                    else:
                        values.append(analysis.value_text(row, "earlier" if side == "e" else "later")
                                      if row[f"{side}_st"] == 2 else "")
                line = [row["kdisp"], CLASS_LABELS.get(row["cls"], row["cls"]), analysis.reason_text(row),
                        row["e_row"] or "", row["l_row"] or "", *values,
                        "" if rejected else _machine(row["eff"], analysis.places)]
                raw_e, raw_l = row.get("rawE"), row.get("rawL")
                for index in range(len(pairs)):
                    line += [raw_e[index] if raw_e else "", raw_l[index] if raw_l else ""]
                write(line)
    return count


def write_summary_csv(manifest: dict, path: Path) -> None:
    totals = manifest["totals"]
    with _open_csv(path) as handle:
        write = _writer(handle)
        write(["item", "records", "amount"])
        write(["Earlier total", manifest["rows"]["earlierInScope"], totals["earlier"]])
        for bucket in manifest["buckets"]:
            write([CLASS_LABELS[bucket["id"]], bucket["count"], bucket["effect"]])
        write(["Unexplained", "", totals["unexplained"]])
        write(["Later total", manifest["rows"]["laterInScope"], totals["later"]])
        write(["Change", "", totals["delta"]])
        write(["Verdict", "", manifest["verdict"]["title"]])


def write_categories_csv(analysis: Analysis, path: Path, job: Job) -> None:
    with _open_csv(path) as handle:
        write = _writer(handle)
        write(["column", "value", "is_blank", "earlier", "later", "change", "records", *COMPONENTS])
        for i, name in enumerate(analysis.categories):
            job.check()
            for row in analysis.category_rows(i, limit=None):
                write([name, row["key"] or "(blank)", "yes" if row["isBlank"] else "no", plain(row["earlier"]),
                       plain(row["later"]), plain(row["delta"]), row["count"],
                       *[plain(row["components"].get(c, (Decimal(0), 0))[0]) for c in COMPONENTS]])


def write_csv_folder(analysis: Analysis, manifest: dict, folder: Path, selection: Selection | None = None,
                     job: Job | None = None) -> Path:
    """records.csv, summary.csv, categories.csv and manifest.json in ``folder``."""
    job = job or Job()
    folder.parent.mkdir(parents=True, exist_ok=True)
    partial = folder.parent / f".metricroot-{uuid.uuid4().hex}"
    partial.mkdir()
    try:
        write_records_csv(analysis, partial / "records.csv", selection or Selection(), job)
        write_summary_csv(manifest, partial / "summary.csv")
        write_categories_csv(analysis, partial / "categories.csv", job)
        (partial / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False),
                                               encoding="utf-8")
        job.check()
        if folder.is_dir():
            # macOS keeps a "._" companion beside each file on ExFAT and moves it along.
            for item in [p for p in partial.iterdir() if not p.name.startswith("._")]:
                os.replace(item, folder / item.name)
        else:
            os.replace(partial, folder)
    finally:
        shutil.rmtree(partial, ignore_errors=True)
    return folder


# ---------------------------------------------------------------------- report

def _e(value) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def _num(value: Decimal | str, places: int, plus: bool = True) -> str:
    value = Decimal(value)
    tone = "pos" if value > 0 else "neg" if value < 0 else ""
    text = signed(value, places) if plus else number(value, places)
    return f'<td class="num {tone if plus else ""}">{_e(text)}</td>'


def _table(css: str, head: list[tuple[str, bool]], rows: list[str], foot: str = "") -> str:
    cells = "".join(f'<th scope="col"{" class=\"num\"" if numeric else ""}>{_e(t)}</th>' for t, numeric in head)
    return (f'<div class="table-wrap"><table class="{css}"><thead><tr>{cells}</tr></thead>'
            f'<tbody>{"".join(rows)}</tbody>{f"<tfoot>{foot}</tfoot>" if foot else ""}</table></div>')


def _config_rows(manifest: dict) -> list[tuple[str, str]]:
    config = manifest["config"]
    metric = config["metric"]
    renamed = [f"{p['earlier']} → {p['later']}" for p in config["mapping"] if p["earlier"] != p["later"]]
    types = {c["name"]: c["type"] for c in manifest["files"]["earlier"]["schema"]}
    filters = [f"{f['column']} {op_label(f['op'], types.get(f['column'], ''))} "
               f"{'' if f['op'] in ('blank', 'not_blank') else f.get('value', '')}".strip()
               for f in config["filters"]]
    styles = manifest.get("numberStyles", {})
    names = {"en": "1,234.56", "eu": "1.234,56"}
    return [
        ("Measure", "Count of records" if metric["kind"] == "count" else f"Sum of {metric['column']}"),
        ("Records matched on", " and ".join(config["keys"])),
        ("Grouped by", ", ".join(config["categories"]) or "Nothing"),
        ("Filters", "; ".join(filters) or "None"),
        ("Columns compared", ", ".join(p["earlier"] for p in config["mapping"])),
        ("Columns matched under different names", ", ".join(renamed) or "None"),
        ("Number style", f"{config['numberStyle']} (earlier read as {names.get(styles.get('earlier'), '-')}, "
                         f"later as {names.get(styles.get('later'), '-')})"),
        ("Tolerance", config["tolerance"]),
    ]


def report_html(analysis: Analysis, manifest: dict, job: Job | None = None) -> str:
    job = job or Job()
    places = manifest["decimals"]
    totals = manifest["totals"]
    verdict = manifest["verdict"]
    earlier, later, delta = (Decimal(totals[k]) for k in ("earlier", "later", "delta"))
    config = manifest["config"]
    metric = "Count of records" if config["metric"]["kind"] == "count" else f"Sum of {config['metric']['column']}"
    files = manifest["files"]
    out = [f"<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\">"
           f"<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">"
           f"<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; style-src 'unsafe-inline'\">"
           f"<title>{_e(manifest['name'])} - Metricroot report</title><style>{stylesheet()}</style></head><body>",
           f"<header><h1>{_e(manifest['name'])}</h1><p>{_e(metric)}. {_e(files['earlier']['fileName'])} compared "
           f"with {_e(files['later']['fileName'])}. Run {_e(manifest['createdAt'])}.</p></header><main>"]

    out.append(f'<section class="verdict verdict--{_e(verdict["level"])}"><h2>{_e(verdict["title"])}</h2><ul>'
               + "".join(f"<li>{_e(r)}</li>" for r in verdict["reasons"]) + "</ul></section>")
    checks = manifest["checks"]
    out.append('<section><h2>Checks</h2>')
    if checks:
        out.append('<ul class="checks">' + "".join(
            f'<li class="{_e(c["severity"])} check--{_e(c["severity"])}"><strong>{_e(c["severity"].title())}: '
            f'{_e(c["title"])}</strong><p>{_e(c["detail"])}</p></li>' for c in checks) + "</ul>")
    else:
        out.append("<p>No problems were found.</p>")
    out.append("</section>")

    figures = "".join(f'<p><span class="muted">{label}</span><span class="value num">{_e(value)}</span></p>'
                      for label, value in (("Earlier", number(earlier, places)), ("Later", number(later, places)),
                                           (f"Change ({percent(earlier, delta)})", signed(delta, places))))
    out.append(f'<section class="change"><h2>Change</h2><div class="headline">{figures}</div>'
               f'<p>{_e(sentence(manifest, metric))}</p></section>')

    rows = [f'<tr><th scope="row">Earlier total</th><td class="num">{manifest["rows"]["earlierInScope"]:,}</td>'
            f'{_num(earlier, places, plus=False)}</tr>']
    for bucket in manifest["buckets"]:
        if bucket["count"] or bucket["id"] in ("new", "removed", "changed", "moved"):
            rows.append(f'<tr><th scope="row">{_e(CLASS_LABELS[bucket["id"]])}</th><td class="num">'
                        f'{bucket["count"]:,}</td>{_num(bucket["effect"], places)}</tr>')
    rows.append(f'<tr><th scope="row">Unexplained</th><td class="num"></td>'
                f'{_num(totals["unexplained"], places)}</tr>')
    foot = (f'<tr><th scope="row">Later total</th><td class="num">{manifest["rows"]["laterInScope"]:,}</td>'
            f'{_num(later, places, plus=False)}</tr>')
    out.append('<section><h2>Reconciliation</h2><p>The earlier total plus every line below it equals the later '
               f'total. Tolerance for the unexplained line: {_e(totals["tolerance"])}.</p>'
               + _table("bridge", [("Line", False), ("Records", True), ("Amount", True)], rows, foot) + "</section>")

    for i, name in enumerate(analysis.categories):
        job.check()
        found = analysis.category_rows(i, limit=TOP_CATEGORIES)
        used = [c for c in COMPONENTS if any(c in r["components"] for r in found)]
        head = [(name, False), ("Earlier", True), ("Later", True), ("Change", True), ("Records", True),
                *[(COMPONENT_LABELS[c], True) for c in used]]
        body = []
        for r in found:
            label = category_label(r["key"]) if not r["isTail"] else r["label"]
            cells = "".join(_num(r["components"][c][0], places) if c in r["components"] else '<td class="num"></td>'
                            for c in used)
            body.append(f'<tr><th scope="row">{_e(label)}</th>{_num(r["earlier"], places, plus=False)}'
                        f'{_num(r["later"], places, plus=False)}{_num(r["delta"], places)}'
                        f'<td class="num">{r["count"]:,}</td>{cells}</tr>')
        out.append(f'<section><h2>By {_e(name)}</h2>' + _table("breakdown", head, body) + "</section>")

    total_records, _ = analysis.open_view(Selection())
    shown = analysis.rows(0, REPORT_RECORDS)
    head = [(c["title"], c["numeric"]) for c in analysis.columns()]
    body = []
    for row in shown:
        cells = ""
        for index, c in enumerate(analysis.cells(row)):
            text = _e(c["text"])
            if index == 1:
                text = f'<span class="kind kind--{_e(row["cls"])}">{text}</span>'
            cells += f'<td{" class=\"num\"" if c["numeric"] else ""}>{text}</td>'
        body.append(f"<tr>{cells}</tr>")
    note = (f"All {total_records:,} records that differ, largest effect first."
            if total_records <= REPORT_RECORDS else
            f"The {REPORT_RECORDS:,} records with the largest effect, out of {total_records:,}. The CSV export "
            "has all of them.")
    out.append(f'<section><h2>Records</h2><p>{_e(note)}</p>' + _table("records", head, body) + "</section>")

    out.append('<section><h2>Configuration</h2><table class="config"><tbody>'
               + "".join(f'<tr><th scope="row">{_e(k)}</th><td>{_e(v)}</td></tr>' for k, v in _config_rows(manifest))
               + "</tbody></table></section>")

    rules = [
        "The earlier and later totals are added up from each file on its own, with exact decimal arithmetic.",
        "Every record that meets the filters gets exactly one class, so nothing is counted twice.",
        "New: the key is only in the later file. Removed: only in the earlier file. Changed: in both, the value "
        "differs. Moved: in both, a grouped column differs (the whole change is counted once, here). Entered or "
        "left filter: in both files, meeting the filters in only one.",
        "Uncertain: the key is repeated or missing, or a value is not a number. Rows with repeated keys are never "
        "paired. An unreadable value counts as 0.",
        "A blank value counts as 0. Numbers keep up to 10 decimal places.",
        "Unexplained is the change minus everything above. It is shown even when it is zero.",
        "Within a grouped column, later total minus earlier total equals new + removed + changed + moved in + "
        "moved out + filter changes + uncertain.",
        "Metricroot shows which records account for a change. It does not say why they changed.",
        *RULES,
    ]
    out.append('<section><h2>How this was calculated</h2><ul class="rules">'
               + "".join(f"<li>{_e(r)}</li>" for r in rules) + "</ul></section>")

    file_rows = []
    for side in ("earlier", "later"):
        f = files[side]
        extra = ", ".join(x for x in (f["format"], f.get("encoding"), f.get("sheet") and f"sheet {f['sheet']}") if x)
        file_rows.append(f'<tr><th scope="row">{side.title()}</th><td>{_e(f["fileName"])}</td><td>{_e(extra)}</td>'
                         f'<td class="num">{f["rowCount"]:,}</td><td class="num">{f["size"]:,}</td>'
                         f'<td><code class="hash">{_e(f["sha256"])}</code></td></tr>')
    out.append('<section><h2>Files</h2>' + _table("files", [("Side", False), ("Name", False), ("Read as", False),
                                                           ("Rows", True), ("Bytes", True), ("SHA-256", False)],
                                                  file_rows) + "</section>")
    out.append(f'<section><h2>Reproducing this</h2><p>Metricroot {_e(manifest["appVersion"])}, engine '
               f'{_e(manifest["engineVersion"])}, DuckDB {_e(manifest["duckdbVersion"])}. Keep the two files with '
               "the hashes above and the manifest.json from the CSV export, then run:</p>"
               "<pre><code>python -m metricroot.engine rerun --manifest manifest.json --earlier EARLIER_FILE "
               "--later LATER_FILE</code></pre></section>")
    out.append(f'</main><footer>Made by Metricroot {_e(manifest["appVersion"])} on this computer. It shows which '
               "records account for a change, not why they changed.</footer></body></html>\n")
    return "".join(out)


def write_report(analysis: Analysis, manifest: dict, target: Path, job: Job | None = None) -> Path:
    text = report_html(analysis, manifest, job)
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(f".{uuid.uuid4().hex}.part")
    try:
        partial.write_text(text, encoding="utf-8")
        os.replace(partial, target)
    finally:
        partial.unlink(missing_ok=True)
    return target
