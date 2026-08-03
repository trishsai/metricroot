"""Turning an analysis into the plain lists and dicts the QML reads."""

from __future__ import annotations

import errno
from decimal import Decimal

from ..engine.compare import CLASSES, COMPONENTS
from ..engine.config import op_label
from ..engine.errors import EngineError
from ..engine.explore import CLASS_LABELS, COMPONENT_LABELS, Analysis, Selection, sentence
from ..engine.fmt import number, percent, sign, signed
from ..engine.text import plural
from .library import when_text

ALWAYS_SHOWN = ("new", "removed", "changed", "moved")


def explain(error: Exception) -> tuple[str, str]:
    """A title and a plain sentence for anything that went wrong."""
    if isinstance(error, EngineError):
        return error.title, error.detail
    text = str(error)
    if getattr(error, "errno", None) == errno.ENOSPC or "No space left" in text:
        return "Not enough disk space", "Free some space on this computer and try again."
    if isinstance(error, MemoryError) or "Out of Memory" in text:
        return "Not enough memory for this", "Close other programs and try again."
    return "Something went wrong", f"{type(error).__name__}: {text[:300]}"


def records_text(count: int) -> str:
    return plural(count, "record")


def check_dict(check: dict) -> dict:
    return {"id": check["id"], "severity": check["severity"], "title": check["title"], "detail": check["detail"],
            "count": check["count"], "hasRows": bool(check.get("hasRows"))}


def _filters_text(manifest: dict) -> str:
    types = {c["name"]: c["type"] for c in manifest["files"]["earlier"]["schema"]}
    parts = []
    for f in manifest["config"]["filters"]:
        value = "" if f["op"] in ("blank", "not_blank") else f" {f.get('value', '')}"
        parts.append(f"{f['column']} {op_label(f['op'], types.get(f['column'], ''))}{value}")
    return " and ".join(parts)


def summary(manifest: dict, name: str, is_sample: bool) -> dict:
    places = manifest["decimals"]
    totals = manifest["totals"]
    earlier, later, delta, unexplained, tolerance = (
        Decimal(totals[k]) for k in ("earlier", "later", "delta", "unexplained", "tolerance"))
    metric = manifest["config"]["metric"]
    metric_text = "Count of records" if metric["kind"] == "count" else f"Sum of {metric['column']}"
    rows = manifest["rows"]

    def rows_text(side: str) -> str:
        text = plural(rows[side], "row")
        if manifest["config"]["filters"]:
            text += f", {rows[side + 'InScope']:,} in the filters"
        return text

    return {
        "runId": manifest["runId"], "name": name, "metricText": metric_text,
        "earlierLabel": manifest["files"]["earlier"]["fileName"], "laterLabel": manifest["files"]["later"]["fileName"],
        "earlierRowsText": rows_text("earlier"), "laterRowsText": rows_text("later"),
        "earlier": float(earlier), "later": float(later), "delta": float(delta),
        "earlierText": number(earlier, places), "laterText": number(later, places),
        "deltaText": signed(delta, places), "percentText": percent(earlier, delta), "direction": sign(delta),
        "verdict": manifest["verdict"]["level"], "verdictTitle": manifest["verdict"]["title"],
        "reasons": list(manifest["verdict"]["reasons"]), "sentence": sentence(manifest, metric_text),
        "unexplained": float(unexplained), "unexplainedText": signed(unexplained, places),
        "toleranceText": number(tolerance, places), "reconciles": bool(manifest["reconciles"]),
        "filtersText": _filters_text(manifest), "whenText": when_text(manifest["createdAt"]), "isSample": is_sample,
    }


def _steps(manifest: dict) -> list[dict]:
    """The waterfall: one step per kind of change, plus unexplained if it matters."""
    buckets = {b["id"]: b for b in manifest["buckets"]}
    steps = [(c, buckets[c]["count"], Decimal(buckets[c]["effect"])) for c in CLASSES
             if c in buckets and (buckets[c]["count"] or c in ALWAYS_SHOWN)]
    unexplained = Decimal(manifest["totals"]["unexplained"])
    if abs(unexplained) > Decimal(manifest["totals"]["tolerance"]):
        steps.append(("unexplained", 0, unexplained))
    return steps


def bridge(manifest: dict) -> list[dict]:
    places = manifest["decimals"]
    running = Decimal(manifest["totals"]["earlier"])
    out = []
    for ident, count, effect in _steps(manifest):
        out.append({"id": ident, "label": CLASS_LABELS[ident], "delta": float(effect),
                    "deltaText": signed(effect, places), "count": count, "countText": records_text(count),
                    "start": float(running), "end": float(running + effect)})
        running += effect
    return out


def equation(manifest: dict) -> list[dict]:
    places = manifest["decimals"]
    out = [{"label": "Earlier total", "text": number(Decimal(manifest["totals"]["earlier"]), places)}]
    out += [{"label": CLASS_LABELS[i], "text": signed(effect, places)} for i, _, effect in _steps(manifest)]
    out.append({"label": "Later total", "text": number(Decimal(manifest["totals"]["later"]), places)})
    return out


def categories(analysis: Analysis, dimension: int) -> list[dict]:
    places = analysis.places
    out = []
    for row in analysis.category_rows(dimension):
        segments = []
        for component in COMPONENTS:
            if component in row["components"]:
                delta, count = row["components"][component]
                segments.append({"id": component, "label": COMPONENT_LABELS[component], "delta": float(delta),
                                 "deltaText": signed(delta, places), "count": count})
        out.append({"key": row["key"], "label": row["label"], "isBlank": row["isBlank"], "isTail": row["isTail"],
                    "earlierText": number(row["earlier"], places), "laterText": number(row["later"], places),
                    "delta": float(row["delta"]), "deltaText": signed(row["delta"], places), "count": row["count"],
                    "segments": segments})
    return out


def selection(analysis: Analysis, chosen: Selection) -> dict:
    count, total = analysis.selection_summary(chosen)
    text = signed(total, analysis.places)
    these = "This 1 record accounts" if count == 1 else f"These {count:,} records account"
    if not count:
        words = "No records here."
    elif chosen.kind == "all":
        words = f"{these} for the change of {text}."
    elif chosen.kind == "check":
        words = f"{'This row is' if count == 1 else f'These {count:,} rows are'} behind this check."
    else:
        words = f"{these} for {text} of the change."
    return {"kind": chosen.kind, "id": chosen.id, "component": chosen.component,
            "title": analysis.selection_title(chosen), "deltaText": text, "countText": records_text(count),
            "sentence": words}


EMPTY_SELECTION = {"kind": "all", "id": "", "component": "", "title": "", "deltaText": "", "countText": "",
                   "sentence": ""}
