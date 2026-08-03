"""What to compare: the column mapping, key, measure, categories and filters.

Columns are always referred to by their name in the **earlier** file.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from decimal import Decimal, InvalidOperation

from .dataset import Dataset
from .db import Job, connect, sql_str
from .errors import EngineError
from .text import trim_sql

NUMBER_STYLES = {"auto": None, "1,234.56": "en", "1.234,56": "eu"}
DEFAULT_TOLERANCE = "0.000001"

FILTER_OPS = [
    ("eq", "is", True), ("ne", "is not", True), ("in", "is one of", True), ("contains", "contains", True),
    ("gt", "is greater than", True), ("ge", "is at least", True), ("lt", "is less than", True),
    ("le", "is at most", True), ("blank", "is blank", False), ("not_blank", "is not blank", False),
]
OP_LABELS = {op: label for op, label, _ in FILTER_OPS}
_DATE_LABELS = {"gt": "is after", "ge": "is on or after", "lt": "is before", "le": "is on or before"}


@dataclass
class Config:
    mapping: list[dict] = field(default_factory=list)  # [{"earlier": name, "later": name}]
    keys: list[str] = field(default_factory=list)
    metric_kind: str = "sum"
    metric_column: str = ""
    categories: list[str] = field(default_factory=list)
    filters: list[dict] = field(default_factory=list)  # [{"column", "op", "value"}]
    number_style: str = "auto"
    tolerance: str = DEFAULT_TOLERANCE

    def later_name(self, earlier: str) -> str:
        return next((p["later"] for p in self.mapping if p["earlier"] == earlier), "")

    def to_dict(self) -> dict:
        data = asdict(self)
        return {
            "mapping": data["mapping"], "keys": data["keys"],
            "metric": {"kind": self.metric_kind, "column": self.metric_column if self.metric_kind == "sum" else ""},
            "categories": data["categories"], "filters": data["filters"], "numberStyle": self.number_style,
            "tolerance": self.tolerance,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Config":
        metric = data.get("metric") or {}
        return cls(
            mapping=[dict(p) for p in data.get("mapping", [])], keys=list(data.get("keys", [])),
            metric_kind=metric.get("kind", "sum"), metric_column=metric.get("column", ""),
            categories=list(data.get("categories", [])), filters=[dict(f) for f in data.get("filters", [])],
            number_style=data.get("numberStyle", "auto"), tolerance=str(data.get("tolerance", DEFAULT_TOLERANCE)),
        )

    def metric_label(self) -> str:
        if self.metric_kind == "count":
            return "Count of records"
        return f"Sum of {self.metric_column}" if self.metric_column else ""

    def missing(self, earlier: Dataset, later: Dataset) -> list[tuple[str, str]]:
        """Columns the configuration needs that a file does not have: (side, name)."""
        needed = [*self.keys, *self.categories, *(f["column"] for f in self.filters)]
        if self.metric_kind == "sum" and self.metric_column:
            needed.append(self.metric_column)
        out: list[tuple[str, str]] = []
        for name in dict.fromkeys(needed):
            if earlier.column(name) is None:
                out.append(("earlier", name))
            other = self.later_name(name)
            if not other:
                out.append(("later", name))
            elif later.column(other) is None:
                out.append(("later", other))
        return out

    def problem(self, earlier: Dataset, later: Dataset) -> str:
        """Why this cannot run yet, in words. Empty when it can."""
        if not self.keys:
            return "Choose the column that identifies each record (Match on)."
        if self.metric_kind == "sum" and not self.metric_column:
            return "Choose the number that changed (Measure), or count records instead."
        missing = self.missing(earlier, later)
        if missing:
            side, name = missing[0]
            return f"The column “{name}” is missing from the {side} file."
        if self.metric_kind == "sum" and self.metric_column in self.keys:
            return "The measure cannot also be a matching column."
        try:
            if Decimal(self.tolerance) < 0:
                return "The tolerance cannot be negative."
        except InvalidOperation:
            return "The tolerance is not a number."
        return ""


def op_label(op: str, column_type: str) -> str:
    if column_type == "date" and op in _DATE_LABELS:
        return _DATE_LABELS[op]
    return OP_LABELS.get(op, op)


def filter_type(earlier: Dataset, later: Dataset, config: Config, column: str) -> str:
    """"number", "date" or "text": how a filter on this column compares."""
    if config.metric_kind == "sum" and column == config.metric_column:
        return "number"  # however many of its values are unreadable
    found = [c for c in (earlier.column(column), later.column(config.later_name(column)))
             if c is not None and c["type"] != "empty"]
    kinds = {c["type"] for c in found}
    if kinds == {"date"}:
        return "date"
    mostly_numbers = found and not kinds & {"date", "boolean"} and all(
        c["numericShare"] >= 0.75 and not c["leadingZeros"] for c in found)
    return "number" if mostly_numbers else "text"


# ---------------------------------------------------------------- suggestions

def _plain(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", name.lower())


def _tokens(name: str) -> set[str]:
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", name)
    return {t for t in re.split(r"[^a-z0-9]+", spaced.lower()) if t}


def _compatible(a: str, b: str) -> bool:
    if a == b or "empty" in (a, b):
        return True
    return {a, b} <= {"integer", "decimal"} or {a, b} <= {"integer", "text"}


def _values(con, alias: str, column: dict, limit: int = 2000) -> set[str]:
    rows = con.execute(
        f"SELECT DISTINCT t FROM (SELECT {trim_sql(column['sql'])} AS t FROM {alias}.raw ORDER BY __row "
        f"LIMIT {limit}) WHERE t <> ''").fetchall()
    return {r[0] for r in rows}


def suggest_mapping(earlier: Dataset, later: Dataset, job: Job | None = None) -> list[dict]:
    """Pairs of columns: [{"earlier", "later", "match": "exact"|"guessed"}]."""
    job = job or Job()
    pairs: dict[str, tuple[str, str]] = {}
    free = list(later.names)
    for name in earlier.names:
        if name in free:
            pairs[name] = (name, "exact")
            free.remove(name)
    for name in earlier.names:
        if name in pairs:
            continue
        same = [n for n in free if _plain(n) == _plain(name)]
        others = [n for n in earlier.names if n not in pairs and _plain(n) == _plain(name)]
        if len(same) == 1 and len(others) == 1:
            pairs[name] = (same[0], "exact")
            free.remove(same[0])

    remaining = [n for n in earlier.names if n not in pairs]
    if remaining and free:
        con = connect()
        try:
            with job.watch(con):
                con.execute(f"ATTACH {sql_str(earlier.db_path)} AS e (READ_ONLY)")
                con.execute(f"ATTACH {sql_str(later.db_path)} AS l (READ_ONLY)")
                scored = []
                earlier_values = {n: _values(con, "e", earlier.column(n)) for n in remaining[:40]}
                later_values = {n: _values(con, "l", later.column(n)) for n in free[:40]}
                for a, va in earlier_values.items():
                    for b, vb in later_values.items():
                        job.check()
                        ca, cb = earlier.column(a), later.column(b)
                        if not _compatible(ca["type"], cb["type"]):
                            continue
                        ta, tb = _tokens(a), _tokens(b)
                        shared = len(ta & tb) / max(1, len(ta | tb))
                        inside = _plain(a) in _plain(b) or _plain(b) in _plain(a)
                        overlap = len(va & vb) / max(1, min(len(va), len(vb))) if va and vb else 0.0
                        score = shared + (0.3 if inside else 0.0) + overlap
                        if score >= 0.9 or (overlap >= 0.6 and (shared > 0 or inside)):
                            scored.append((score, a, b))
                for _, a, b in sorted(scored, key=lambda s: (-s[0], s[1], s[2])):
                    if a not in pairs and b in free:
                        pairs[a] = (b, "guessed")
                        free.remove(b)
        finally:
            con.close()
    return [{"earlier": n, "later": pairs[n][0], "match": pairs[n][1]} for n in earlier.names if n in pairs]


_METRIC_WORDS = ["revenue", "amount", "total", "sales", "value", "gross", "cost", "profit", "margin",
                 "balance", "spend", "quantity", "qty", "units", "hours"]
_RATE_WORDS = {"price", "rate", "unit", "percent", "pct", "ratio", "avg", "average"}
_CATEGORY_WORDS = ["region", "category", "product", "channel", "segment", "country", "status", "type", "team",
                   "department", "store", "brand"]


def _numeric(column: dict) -> bool:
    return column["type"] in ("integer", "decimal")


def _metric_rank(name: str) -> int:
    tokens = _tokens(name)
    if tokens & _RATE_WORDS:
        return 1000
    for rank, word in enumerate(_METRIC_WORDS):
        # Short words must stand alone: "cost" is not in "costume".
        if word in tokens or (len(word) >= 5 and word in _plain(name)):
            return rank
    return 500


def suggest(earlier: Dataset, later: Dataset, mapping: list[dict], job: Job | None = None) -> dict:
    """Keys, measure and categories, only where the evidence is good."""
    job = job or Job()
    pairs = [(earlier.column(p["earlier"]), later.column(p["later"])) for p in mapping]
    pairs = [(a, b) for a, b in pairs if a and b]
    rows = (earlier.meta["rowCount"], later.meta["rowCount"])
    con = connect()
    try:
        with job.watch(con):
            con.execute(f"ATTACH {sql_str(earlier.db_path)} AS e (READ_ONLY)")
            con.execute(f"ATTACH {sql_str(later.db_path)} AS l (READ_ONLY)")

            def overlap(a: dict, b: dict) -> float:
                left = _values(con, "e", a)
                if not left:
                    return 0.0
                column = trim_sql(b["sql"])
                found = con.execute(f"SELECT count(*) FROM (SELECT DISTINCT {column} AS t FROM l.raw) "
                                    "WHERE t IN (SELECT unnest(?))", [list(left)]).fetchone()[0]
                return found / min(len(left), rows[1])

            def uniqueness(column: dict, total: int) -> float:
                return min(column["distinctCount"], total) / total

            candidates = []
            for index, (a, b) in enumerate(pairs):
                if a["type"] in ("decimal", "boolean", "empty") or b["type"] in ("decimal", "boolean", "empty"):
                    continue
                unique = min(uniqueness(a, rows[0]), uniqueness(b, rows[1]))
                if unique >= 0.9:
                    candidates.append((min(a["keyScore"], b["keyScore"]) + unique, -index, a, b))
            keys: list[str] = []
            for _, _, a, b in sorted(candidates, key=lambda c: (c[0], c[1]), reverse=True):
                job.check()
                if overlap(a, b) >= 0.2:
                    keys = [a["name"]]
                    break
            if not candidates:
                keys = _composite_key(con, pairs, rows, job)

            metric = ""
            numeric = [a for a, b in pairs if _numeric(a) and _numeric(b) and a["name"] not in keys
                       and not re.search(r"(^|_| )(id|no|number|code|year|month|day)$", a["name"].lower())]
            if numeric:
                best = sorted(numeric, key=lambda c: _metric_rank(c["name"]))[0]
                if len(numeric) == 1 or _metric_rank(best["name"]) < 500:
                    metric = best["name"]

            categories = []
            for index, (a, b) in enumerate(pairs):
                if a["name"] in keys or a["name"] == metric:
                    continue
                if a["type"] not in ("text", "boolean") or b["type"] not in ("text", "boolean", "empty"):
                    continue
                if not (2 <= a["distinctCount"] <= 50 and a["distinctCount"] <= max(2, rows[0] * 0.5)):
                    continue
                words = _tokens(a["name"])
                rank = next((i for i, w in enumerate(_CATEGORY_WORDS) if w in words), len(_CATEGORY_WORDS))
                categories.append((rank, index, a["name"]))
            chosen = sorted(categories)[:3]
            chosen = [name for _, _, name in sorted(chosen, key=lambda c: c[1])]
    finally:
        con.close()
    return {"keys": keys, "metricKind": "sum", "metricColumn": metric, "categories": chosen}


def _composite_key(con, pairs, rows, job: Job) -> list[str]:
    """Two columns that together identify rows in both files."""
    usable = [(a, b) for a, b in pairs if a["type"] in ("text", "integer", "date") and a["distinctCount"] > 1]
    usable = sorted(usable, key=lambda p: -p[0]["distinctCount"])[:5]
    for i, (a1, b1) in enumerate(usable):
        for a2, b2 in usable[i + 1:]:
            job.check()
            if a1["distinctCount"] * a2["distinctCount"] < 0.98 * rows[0]:
                continue
            good = True
            for alias, first, second, total in (("e", a1, a2, rows[0]), ("l", b1, b2, rows[1])):
                distinct = con.execute(f"SELECT count(*) FROM (SELECT DISTINCT {first['sql']}, {second['sql']} "
                                       f"FROM {alias}.raw)").fetchone()[0]
                good = good and distinct >= 0.98 * total
            if good:
                order = [p[0]["name"] for p in pairs]
                return sorted([a1["name"], a2["name"]], key=order.index)
    return []


def require_runnable(config: Config, earlier: Dataset, later: Dataset) -> None:
    problem = config.problem(earlier, later)
    if problem:
        raise EngineError("This comparison can’t run yet", problem)
