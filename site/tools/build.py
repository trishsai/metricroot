"""Build index.html from the app's real sample result.

    python site/tools/build.py STORY.json

STORY.json is written by site/tools/story.py from an exported comparison, so
every number on the page comes from the app and none is typed by hand.
"""
import html, json, sys
from pathlib import Path

here = Path(__file__).resolve().parent
story = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
kinds = ["new", "removed", "changed", "moved", "uncertain"]
page = (here / "index.template.html").read_text(encoding="utf-8")
rows = [f'          <li data-k="{kinds.index(r["id"])}"><span>{html.escape(r["label"])}</span><span>{html.escape(r["deltaText"])}</span></li>'
        for r in story["bridge"] if r["count"] and r["id"] in kinds]
rows.append(f'          <li><span>Change</span><span>{html.escape(story["deltaText"])}</span></li>')
values = {k: html.escape(str(v)) for k, v in story.items() if isinstance(v, (str, int))}
values |= {"ledger": "\n".join(rows), "cells": json.dumps([kinds.index(k) if k in kinds else -1 for k in story["cells"]], separators=(",", ":"))}
for key, value in values.items():
    page = page.replace("{{" + key + "}}", value)
if "{{" in page:
    sys.exit("missing value for " + page.split("{{", 1)[1].split("}}")[0])
(here.parent / "index.html").write_text(page, encoding="utf-8")
print("index.html", len(page), "bytes,", len(story["cells"]), "marks")
