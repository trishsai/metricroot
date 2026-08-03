"""Reading a finished analysis: selections, evidence rows and single records.

Used by the app, the exports and the command line, so that all three show the
same records and the same words.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from .compare import AFFECTED_SQL, COMPONENTS, category_contributions
from .db import connect, sql_str
from .errors import EngineError
from .fmt import number, plain, sign, signed

CLASS_LABELS = {
    "new": "New", "removed": "Removed", "changed": "Changed", "moved": "Moved",
    "entered_filter": "Entered filter", "left_filter": "Left filter", "uncertain": "Uncertain",
    "unchanged": "Unchanged", "excluded": "Outside filters", "rejected": "Not read", "unexplained": "Unexplained",
}
COMPONENT_LABELS = {
    "new": "New", "removed": "Removed", "changed": "Changed", "moved_in": "Moved in", "moved_out": "Moved out",
    "entered_filter": "Entered filter", "left_filter": "Left filter", "uncertain": "Uncertain",
}
ARROW = " \u2192 "
BLANK = "(blank)"
OTHERS_KEY = "\x01others"
TOP_CATEGORIES = 40

_REASONS = {
    "new": "This key is only in the later file.",
    "removed": "This key is only in the earlier file.",
    "changed": "In both files; the value differs.",
    "unchanged": "In both files; nothing selected differs.",
    "entered_filter": "In both files; only the later version meets the filters.",
    "left_filter": "In both files; only the earlier version meets the filters.",
    "excluded": "Outside the filters.",
    "duplicate_key": "This key appears more than once, so its rows are not paired.",
    "null_key": "This row has no key, so it cannot be matched.",
    "unreadable": "The value could not be read as a number; it counts as 0.",
}


def category_label(key: str) -> str:
    if key == "":
        return BLANK
    # A real value spelled "(blank)" must not look like an empty one.
    return f"\u201c{key}\u201d (text)" if key == BLANK else key


@dataclass(frozen=True)
class Selection:
    kind: str = "all"  # all | class | category | check
    id: str = ""
    component: str = ""
    dimension: int = 0


class Analysis:
    """One opened analysis.duckdb. Not safe for use from two threads at once."""

    def __init__(self, path: Path, temp_dir: Path | None = None) -> None:
        self._widths: list[int] | None = None
        if not Path(path).is_file():
            raise EngineError("This run’s working data is missing", "Run the comparison again to rebuild it.")
        self.path = Path(path)
        self.con = connect(path, temp_dir=temp_dir or Path(path).parent / "tmp", read_only=True)
        meta = json.loads(self.con.execute("SELECT json FROM meta").fetchone()[0])
        self.outcome: dict = meta["outcome"]
        self.config: dict = meta["config"]
        self.files: dict = meta["files"]
        self.places: int = self.outcome["decimals"]
        self.categories: list[str] = self.config["categories"]
        self.keys: list[str] = self.config["keys"]
        later_of = {p["earlier"]: p["later"] for p in self.config["mapping"]}
        self.pairs: list[dict] = []
        for pair in self.config["mapping"]:
            a = self._column("earlier", pair["earlier"])
            b = self._column("later", later_of[pair["earlier"]])
            if a and b:
                role = ("key" if a["name"] in self.keys else
                        "metric" if self.config["metric"]["kind"] == "sum"
                        and a["name"] == self.config["metric"]["column"] else
                        "category" if a["name"] in self.categories else "other")
                self.pairs.append({"earlier": a, "later": b, "role": role})

    def _column(self, side: str, name: str) -> dict | None:
        return next((c for c in self.files[side]["schema"] if c["name"] == name), None)

    def close(self) -> None:
        self.con.close()

    def interrupt(self) -> None:
        self.con.interrupt()

    # ------------------------------------------------------------ selections

    def metric_name(self) -> str:
        if self.config["metric"]["kind"] == "count":
            return "count"
        return self.config["metric"]["column"]

    def selection_sql(self, selection: Selection) -> str:
        """A SELECT of (rid, eff): which records, and how much each contributes."""
        kind, ident = selection.kind, selection.id
        if kind == "all":
            return f"SELECT rid, effect AS eff FROM records WHERE {AFFECTED_SQL}"
        if kind == "class":
            return f"SELECT rid, effect AS eff FROM records WHERE cls = {sql_str(ident)}"
        if kind == "check":
            return ("SELECT r.rid, r.effect AS eff FROM records r SEMI JOIN "
                    f"(SELECT rid FROM check_rows WHERE check_id = {sql_str(ident)}) c USING (rid)")
        if kind == "category":
            i = int(selection.dimension)
            if not 0 <= i < len(self.categories):
                raise EngineError("No such category column", "")
            if ident == OTHERS_KEY:
                wanted = f"coalesce(v, '') IN (SELECT key FROM ({self._ranked(i)}) WHERE place > {TOP_CATEGORIES})"
            else:
                wanted = f"coalesce(v, '') = {sql_str(ident)}"
            if selection.component:
                if selection.component not in COMPONENTS:
                    raise EngineError("No such kind of change", selection.component)
                wanted += f" AND comp = {sql_str(selection.component)}"
            return (f"SELECT rid, sum(amount)::DECIMAL(38,10) AS eff FROM ({category_contributions(i)}) "
                    f"WHERE {wanted} GROUP BY rid")
        raise EngineError("Unknown selection", kind)

    def selection_summary(self, selection: Selection) -> tuple[int, Decimal]:
        count, total = self.con.execute(
            f"SELECT count(*), sum(eff) FROM ({self.selection_sql(selection)})").fetchone()
        return count, total if total is not None else Decimal(0)

    def selection_title(self, selection: Selection) -> str:
        if selection.kind == "all":
            return "All changed records"
        if selection.kind == "class":
            return f"{CLASS_LABELS.get(selection.id, selection.id)} records"
        if selection.kind == "check":
            found = next((c for c in self.outcome["checks"] if c["id"] == selection.id), None)
            return found["title"] if found else "Check"
        name = self.categories[selection.dimension]
        value = "other values" if selection.id == OTHERS_KEY else category_label(selection.id)
        title = f"{name}: {value}"
        if selection.component:
            title += f", {COMPONENT_LABELS[selection.component].lower()}"
        return title

    # ------------------------------------------------------------ categories

    def _ranked(self, i: int) -> str:
        return (f"SELECT *, row_number() OVER (ORDER BY abs(delta) DESC, records DESC, key) AS place "
                f"FROM cat_values WHERE dim = {int(i)}")

    def category_rows(self, i: int, limit: int | None = TOP_CATEGORIES) -> list[dict]:
        """Values of one category column by |change|, with the rest folded into one row."""
        if not 0 <= i < len(self.categories):
            return []
        total = self.con.execute("SELECT count(*) FROM cat_values WHERE dim = ?", [i]).fetchone()[0]
        cut = limit if limit is not None and total > limit else None
        head = self.con.execute(
            f"SELECT key, blank, earlier, later, delta, records FROM ({self._ranked(i)}) "
            f"{'WHERE place <= ' + str(cut) if cut else ''} ORDER BY place").fetchall()
        parts: dict[str, dict] = {}
        keys = [r[0] for r in head]
        for key, comp, delta, count in self.con.execute(
                "SELECT key, comp, delta, records FROM cat_components WHERE dim = ? "
                "AND key IN (SELECT unnest(?::VARCHAR[]))", [i, keys]).fetchall():
            parts.setdefault(key, {})[comp] = (delta, count)
        rows = [{"key": k, "label": category_label(k), "isBlank": bool(blank), "isTail": False,
                 "earlier": e, "later": l, "delta": d, "count": n, "components": parts.get(k, {})}
                for k, blank, e, l, d, n in head]
        if cut:
            rest = f"SELECT key FROM ({self._ranked(i)}) WHERE place > {cut}"
            e, l, d = self.con.execute(
                f"SELECT sum(earlier), sum(later), sum(delta) FROM ({self._ranked(i)}) WHERE place > {cut}"
            ).fetchone()
            comps = {c: (d2, n) for c, d2, n in self.con.execute(
                f"SELECT comp, sum(delta), sum(records)::BIGINT FROM cat_components WHERE dim = {int(i)} "
                f"AND key IN ({rest}) GROUP BY comp").fetchall()}
            count = self.con.execute(
                f"SELECT count(DISTINCT rid) FROM ({category_contributions(i)}) "
                f"WHERE coalesce(v, '') IN ({rest})").fetchone()[0]
            rows.append({"key": OTHERS_KEY, "label": f"{total - cut:,} others", "isBlank": False, "isTail": True,
                         "earlier": e, "later": l, "delta": d, "count": count, "components": comps})
        return rows

    # ---------------------------------------------------------- evidence rows

    def _text_widths(self) -> list[int]:
        """Widths for the key and category columns, from the text they hold. Worked
        out once, so columns do not jump from one selection to the next."""
        if self._widths is None:
            fit = lambda length, widest: max(90, min(widest, round((length or 0) * 7.4) + 27))
            key = self.con.execute("SELECT max(length(kdisp)) FROM (SELECT kdisp FROM records LIMIT 5000)").fetchone()[0]
            longest = dict(self.con.execute("SELECT dim, max(length(key)) FROM cat_values GROUP BY dim").fetchall())
            # A moved record shows both values: "East \u2192 North"
            for i in range(len(self.categories)):
                both = self.con.execute(f"""SELECT max(length(coalesce(ec{i}, '{BLANK}')) + length(coalesce(lc{i}, '{BLANK}')) + 3)
                    FROM records WHERE cls = 'moved' AND ec{i} IS DISTINCT FROM lc{i}""").fetchone()[0]
                longest[i] = max(longest.get(i) or 0, both or 0)
            self._widths = [fit(key, 260), *(fit(longest.get(i), 220) for i in range(len(self.categories)))]
        return self._widths

    def columns(self) -> list[dict]:
        key_width, *category_widths = self._text_widths()
        metric = self.metric_name()
        key_title = " \u00b7 ".join(self.keys) if self.keys else "Key"
        out = [
            {"id": "key", "title": key_title, "numeric": False, "sortable": True, "widthHint": key_width},
            {"id": "status", "title": "Status", "numeric": False, "sortable": True, "widthHint": 116},
            {"id": "effect", "title": "Effect", "numeric": True, "sortable": True, "widthHint": 108},
            {"id": "earlier", "title": f"Earlier {metric}", "numeric": True, "sortable": True, "widthHint": 112},
            {"id": "later", "title": f"Later {metric}", "numeric": True, "sortable": True, "widthHint": 112},
        ]
        for i, name in enumerate(self.categories):
            out.append({"id": f"cat{i}", "title": name, "numeric": False, "sortable": True,
                        "widthHint": category_widths[i]})
        out.append({"id": "earlierRow", "title": "Earlier row", "numeric": True, "sortable": True, "widthHint": 92})
        out.append({"id": "laterRow", "title": "Later row", "numeric": True, "sortable": True, "widthHint": 92})
        return out

    def _order(self, column: str, descending: bool) -> str:
        way = "DESC" if descending else "ASC"
        if column == "key":
            first = f"try_cast(r.kdisp AS DOUBLE) {way} NULLS LAST, r.kdisp {way}"
            return first
        if column == "status":
            cases = " ".join(f"WHEN '{c}' THEN {i}" for i, c in enumerate(CLASS_LABELS))
            return f"CASE r.cls {cases} END {way}"
        if column == "effect":
            return f"abs(s.eff) {way}, s.eff {way}"
        if column in ("earlier", "later"):
            return f"r.{column[0]}_m {way} NULLS LAST"
        if column in ("earlierRow", "laterRow"):
            return f"r.{column[0]}_row {way} NULLS LAST"
        i = int(column[3:])
        return f"coalesce(r.lc{i}, r.ec{i}) {way} NULLS LAST"

    def open_view(self, selection: Selection, sort_column: int = 2, descending: bool = True,
                  search: str = "") -> tuple[int, Decimal]:
        """Materialise the ordered rows of a selection. Returns (rows, sum of effect)."""
        columns = self.columns()
        column = columns[sort_column]["id"] if 0 <= sort_column < len(columns) else "effect"
        where = "true"
        if search:
            needle = f"lower({sql_str(search)})"
            fields = ["r.kdisp"]
            for i in range(len(self.categories)):
                fields += [f"r.ec{i}", f"r.lc{i}"]
            where = " OR ".join(f"contains(lower(coalesce({f}, '')), {needle})" for f in fields)
        self.con.execute(f"""CREATE OR REPLACE TEMP TABLE view AS
            SELECT row_number() OVER (ORDER BY {self._order(column, descending)}, r.rid) - 1 AS pos, r.rid, s.eff
            FROM records r JOIN ({self.selection_sql(selection)}) s USING (rid) WHERE {where}
            ORDER BY pos""")
        count, total = self.con.execute("SELECT count(*), sum(eff) FROM view").fetchone()
        return count, total if total is not None else Decimal(0)

    def rows(self, start: int, count: int) -> list[dict]:
        """A page of the current view, with every mapped column of both versions."""
        cats = "".join(f", r.ec{i}, r.lc{i}" for i in range(len(self.categories)))
        cursor = self.con.execute(f"""
            SELECT v.pos, v.eff, r.rid, r.cls, r.reason, r.kdisp, r.e_row, r.l_row, r.e_m, r.l_m,
                   r.e_st, r.l_st{cats}
            FROM (SELECT * FROM view WHERE pos BETWEEN {int(start)} AND {int(start) + int(count) - 1}) v
            JOIN records r USING (rid) ORDER BY v.pos""")
        names = [d[0] for d in cursor.description]
        found = [dict(zip(names, row)) for row in cursor.fetchall()]
        self.attach_raw(found)
        return found

    def attach_raw(self, found: list[dict]) -> None:
        """Add the source text of each row: row["rawE"], row["rawL"]."""
        for side, key, target in (("earlier", "e_row", "rawE"), ("later", "l_row", "rawL")):
            wanted = sorted({r[key] for r in found if r[key] is not None and r["cls"] != "rejected"})
            values: dict[int, tuple] = {}
            columns = [p[side]["sql"] for p in self.pairs]
            if wanted and columns:
                for row in self.con.execute(
                        f"SELECT __row, {', '.join(columns)} FROM src_{side} "
                        f"WHERE __row IN (SELECT unnest(?::BIGINT[]))", [wanted]).fetchall():
                    values[row[0]] = row[1:]
            for r in found:
                r[target] = None if r["cls"] == "rejected" else values.get(r[key])

    # ------------------------------------------------------------ presentation

    def value_text(self, row: dict, side: str) -> str:
        """The measure on one side: "" when the row is absent there."""
        s = side[0]
        if row[f"{s}_row"] is None or row["cls"] == "rejected":
            return ""
        state = row[f"{s}_st"]
        if state == 0:
            return number(row[f"{s}_m"], self.places)
        if state == 1:
            return BLANK
        raw = row.get("rawE" if side == "earlier" else "rawL")
        for index, pair in enumerate(self.pairs):
            if pair["role"] == "metric" and raw is not None:
                return raw[index] or BLANK
        return "unreadable"

    def cells(self, row: dict) -> list[dict]:
        """One dict per evidence column: text, earlierText, laterText, changed, numeric."""
        both = row["e_row"] is not None and row["l_row"] is not None
        rejected = row["cls"] == "rejected"

        def cell(text="", earlier="", later="", changed=False, numeric=False):
            return {"text": text, "earlierText": earlier, "laterText": later, "changed": changed, "numeric": numeric}

        before, after = self.value_text(row, "earlier"), self.value_text(row, "later")
        effect = "" if rejected else signed(row["eff"], self.places)
        moved_value = both and (row["e_m"] != row["l_m"] or row["e_st"] != row["l_st"])
        out = [
            cell(row["kdisp"] or BLANK, row["kdisp"], row["kdisp"]),
            cell(CLASS_LABELS.get(row["cls"], row["cls"])),
            cell(effect, numeric=True),
            cell(before, before, after, moved_value, True),
            cell(after, before, after, moved_value, True),
        ]
        for i in range(len(self.categories)):
            e = "" if row["e_row"] is None or rejected else (row[f"ec{i}"] if row[f"ec{i}"] is not None else BLANK)
            l = "" if row["l_row"] is None or rejected else (row[f"lc{i}"] if row[f"lc{i}"] is not None else BLANK)
            differs = both and row[f"ec{i}"] != row[f"lc{i}"]
            text = f"{e}{ARROW}{l}" if differs else (l if row["l_row"] is not None else e)
            out.append(cell(text, e, l, differs))
        for key in ("e_row", "l_row"):
            text = "" if row[key] is None else f"{row[key]:,}"
            out.append(cell(text, numeric=True))
        return out

    def reason_text(self, row: dict) -> str:
        cls = row["cls"]
        if cls == "uncertain":
            return _REASONS.get(row["reason"], "")
        if cls == "rejected":
            return f"This line {row['reason']}. It is in neither total."
        if cls == "moved":
            names = [n for i, n in enumerate(self.categories) if row[f"ec{i}"] != row[f"lc{i}"]]
            extra = " and so does the value" if row["e_m"] != row["l_m"] else ""
            return f"In both files; {', '.join(names)} differs{extra}."
        return _REASONS.get(cls, "")

    def record(self, row: dict) -> dict:
        """One record with both versions of every mapped column."""
        both = row["e_row"] is not None and row["l_row"] is not None
        fields = []
        if row["cls"] == "rejected":
            side = "earlier" if row["e_row"] is not None else "later"
            fields.append({"name": "Line", "earlier": row["kdisp"] if side == "earlier" else None,
                           "later": row["kdisp"] if side == "later" else None, "changed": False, "role": "other"})
        else:
            raw_e, raw_l = row.get("rawE"), row.get("rawL")
            for index, pair in enumerate(self.pairs):
                a, b = pair["earlier"]["name"], pair["later"]["name"]
                e = raw_e[index] if raw_e is not None else None
                l = raw_l[index] if raw_l is not None else None
                changed = both and (e or "") != (l or "")
                if pair["role"] == "metric" and both and row["e_st"] == 0 and row["l_st"] == 0:
                    changed = row["e_m"] != row["l_m"]
                fields.append({"name": a if a == b else f"{a} / {b}", "earlier": e, "later": l,
                               "changed": bool(changed), "role": pair["role"]})
        return {"key": row["kdisp"] or BLANK, "kind": row["cls"], "kindLabel": CLASS_LABELS.get(row["cls"], row["cls"]),
                "reason": self.reason_text(row), "earlierRow": row["e_row"], "laterRow": row["l_row"],
                "fields": fields}

    def row_text(self, row: dict) -> str:
        """Tab-separated, for pasting into a spreadsheet."""
        cells = [c["text"] for c in self.cells(row)]
        return "\t".join(_safe_cell(c) for c in cells)


def _safe_cell(text: str) -> str:
    text = text.replace("\t", " ").replace("\r", " ").replace("\n", " ")
    from .export import neutralise

    return neutralise(text)


def sentence(outcome: dict, metric_label: str) -> str:
    """One plain sentence: which records account for the change."""
    delta = Decimal(outcome["totals"]["delta"])
    places = outcome["decimals"]
    counts = {b["id"]: b["count"] for b in outcome["buckets"]}
    total = sum(counts.values())
    unexplained = Decimal(outcome["totals"]["unexplained"])
    tolerance = Decimal(outcome["totals"]["tolerance"])
    words = {"new": "new", "removed": "removed", "changed": "changed", "moved": "moved",
             "entered_filter": "entering the filter", "left_filter": "leaving the filter", "uncertain": "uncertain"}
    parts = [f"{counts[c]:,} {w}" for c, w in words.items() if counts.get(c)]
    listed = parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1] if parts else ""
    records = "1 record" if total == 1 else f"{total:,} records"
    if not total:
        text = ("No record differs between the two files." if not delta
                else f"No record accounts for the change of {signed(delta, places)}.")
    elif not delta:
        text = f"The total is the same, although {records} differ: {listed}."
    elif total == 1:
        text = f"1 record accounts for the change of {signed(delta, places)}: {listed}."
    else:
        text = f"{records} account for the change of {signed(delta, places)}: {listed}."
    if abs(unexplained) > tolerance:
        text += f" {signed(unexplained, places)} is not explained by any record."
    return text


__all__ = ["Analysis", "Selection", "sentence", "category_label", "CLASS_LABELS", "COMPONENT_LABELS", "OTHERS_KEY",
           "BLANK", "plain", "sign"]
