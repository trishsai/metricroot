"""Collect the numbers the site shows from an exported comparison of the bundled sample.

    python site/tools/story.py EXPORT_FOLDER STORY.json

EXPORT_FOLDER is what `python -m metricroot.engine compare ... --out` writes.
"""
import csv, json, sys
from decimal import Decimal
from pathlib import Path

root = Path(__file__).resolve().parents[2]
out = Path(sys.argv[1])
read = lambda p: list(csv.DictReader(open(p, encoding="utf-8-sig", newline="")))
sample = root / "app/src/metricroot/sample"
week11, week12 = read(sample / "fernhill-orders-week-11.csv"), read(sample / "fernhill-orders-week-12.csv")
records = read(out / "records.csv")
key = next(k for k in records[0] if k.lower() in ("key", "order_id"))
total = lambda rows: sum(Decimal(r["revenue"]) for r in rows)
signed = lambda d: ("+" if d > 0 else "\u2212" if d < 0 else "") + f"{abs(d):,.2f}"
kinds = {}
for r in records:
    kinds.setdefault(r[key], []).append(r["class"].lower())
cells = [k for i in sorted({r["order_id"] for r in week11 + week12}) for k in kinds.get(i, ["same"])]
labels = [("new", "New"), ("removed", "Removed"), ("changed", "Value changed"), ("moved", "Moved category"), ("uncertain", "Uncertain, repeated key")]
bridge = []
for ident, label in labels:
    mine = [Decimal(r["effect"]) for r in records if r["class"].lower() == ident]
    bridge.append({"id": ident, "label": label, "deltaText": signed(sum(mine)), "count": len(mine), "value": str(sum(mine))})
a, b = total(week11), total(week12)
assert a + sum(Decimal(x["value"]) for x in bridge) == b, "the parts do not add up"
sys.path.insert(0, str(root / "app/src"))
from metricroot import __version__
Path(sys.argv[2]).write_text(json.dumps({
    "earlierText": f"{a:,.2f}", "laterText": f"{b:,.2f}", "deltaText": signed(b - a), "allText": str(len(cells)),
    "sameText": str(cells.count("same")), "changedText": str(len(records)), "version": __version__, "bridge": bridge, "cells": cells,
    "sizeText": "Tested with CSV files of up to 5 million rows each. A million rows per file takes about 15 seconds on an Apple M2 with 16 GB of memory. Excel files take longer to read.",
    "macText": "For Macs with Apple silicon and macOS 14.4 or later, a 40 MB download.",
}, ensure_ascii=False), encoding="utf-8")
print(a, b, b - a, len(cells), "marks")
