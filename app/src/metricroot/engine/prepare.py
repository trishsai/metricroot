"""Typed, per-snapshot tables: key, measure, categories and filter membership.

Each side is prepared on its own. Nothing here joins the two snapshots, which
is what lets their totals check the comparison that follows.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from . import dates, numbers
from .config import NUMBER_STYLES, Config, filter_type
from .dataset import Dataset, native_expr
from .db import Job, sql_str
from .errors import EngineError
from .text import KEY_NULL_TOKENS, in_list, strip, trim_sql

SIDES = ("earlier", "later")


@dataclass
class Side:
    name: str
    dataset: Dataset
    metric: dict | None = None
    keys: list[dict] = field(default_factory=list)
    categories: list[dict | None] = field(default_factory=list)
    style: str = "en"
    style_why: str = "plain"
    style_evidence: dict = field(default_factory=dict)


@dataclass
class Prepared:
    config: Config
    sides: dict[str, Side]
    filters: list[dict]  # [{"column", "type", "op", "value", "sides": {...}}]

    @property
    def has_key(self) -> bool:
        return bool(self.config.keys) and all(len(s.keys) == len(self.config.keys) for s in self.sides.values())


def _column(dataset: Dataset, config: Config, side: str, name: str) -> dict | None:
    if side == "earlier":
        return dataset.column(name)
    other = config.later_name(name)
    return dataset.column(other) if other else None


def resolve_columns(earlier: Dataset, later: Dataset, config: Config) -> dict[str, Side]:
    sides = {}
    for side, dataset in zip(SIDES, (earlier, later)):
        info = Side(side, dataset)
        if config.metric_kind == "sum" and config.metric_column:
            info.metric = _column(dataset, config, side, config.metric_column)
        found = [_column(dataset, config, side, k) for k in config.keys]
        info.keys = [c for c in found if c is not None]
        info.categories = [_column(dataset, config, side, c) for c in config.categories]
        sides[side] = info
    return sides


def decide_styles(con, sides: dict[str, Side], config: Config, column_for=None) -> dict[str, tuple[str, str, dict]]:
    """Number style per side for one column (the measure unless told otherwise)."""
    forced = NUMBER_STYLES.get(config.number_style)
    column_for = column_for or (lambda side: sides[side].metric)
    evidence = {}
    for side in SIDES:
        column = column_for(side)
        if column is None or forced:
            evidence[side] = {"en_only": 0, "eu_only": 0, "amb_comma": 0, "amb_dot": 0}
        else:
            evidence[side] = numbers.resolve_style(con, f"src_{side}", column["sql"], native_expr(column))
    out = {}
    for side in SIDES:
        other = "later" if side == "earlier" else "earlier"
        if forced:
            out[side] = (forced, "chosen", evidence[side])
        else:
            delimiter = sides[side].dataset.meta.get("delimiter")
            style, why = numbers.choose_style(evidence[side], evidence[other], delimiter)
            out[side] = (style, why, evidence[side])
    return out


def _filter_spec(con, sides: dict[str, Side], config: Config, earlier: Dataset, later: Dataset, raw: dict,
                 index: int) -> dict | None:
    column, op, value = raw.get("column", ""), raw.get("op", "eq"), raw.get("value", "")
    found = {s: _column(sides[s].dataset, config, s, column) for s in SIDES}
    if any(c is None for c in found.values()):
        return None  # reported as a missing column; nothing can run
    kind = filter_type(earlier, later, config, column)
    spec = {"column": column, "type": kind, "op": op, "value": value, "columns": found, "index": index}
    if op in ("contains",):
        spec["type"] = "text"
    if spec["type"] == "number" and op not in ("blank", "not_blank"):
        styles = decide_styles(con, sides, config, column_for=lambda s: found[s])
        spec["styles"] = {s: styles[s][0] for s in SIDES}
        spec["targets"] = [parse_filter_number(v, spec["styles"]["later"]) for v in filter_values(value, op, number=True)]
    elif spec["type"] == "number":
        spec["styles"] = {s: "en" for s in SIDES}
        spec["targets"] = []
    if spec["type"] == "date":
        spec["orders"] = {s: dates.day_first(con, f"src_{s}", found[s]["sql"]) for s in SIDES}
        targets = []
        for text in ([] if op in ("blank", "not_blank") else filter_values(value, op)):
            parsed = dates.parse_value(text)
            if parsed is None:
                raise EngineError("That filter value is not a date", f"Write “{text}” as YYYY-MM-DD.")
            targets.append(parsed)
        spec["targets"] = targets
    return spec


def filter_values(value, op: str, number: bool = False) -> list[str]:
    if op != "in":
        return [strip(str(value))]
    # A semicolon separates numbers that contain decimal commas: 12,5; 13,5
    parts = value if isinstance(value, list) else str(value).split(";" if number and ";" in str(value) else ",")
    return [strip(str(p)) for p in parts if strip(str(p))] or [""]


def parse_filter_number(text: str, style: str) -> Decimal:
    import duckdb

    con = duckdb.connect()
    try:
        row = con.execute(numbers.parse_query("(SELECT ?::VARCHAR AS x)", "x", style), [text]).fetchone()
    finally:
        con.close()
    if row is None or row[1] != 0:
        raise EngineError("That filter value is not a number", f"“{text}” could not be read as a number.")
    return row[0]


def filter_sql(spec: dict, side: str, alias: str) -> tuple[str, str]:
    """(join clause, predicate) for one filter against the source table ``r``."""
    column = spec["columns"][side]
    name = f"r.{column['sql']}"
    text = f"coalesce({trim_sql(name)}, '')"
    op, kind = spec["op"], spec["type"]
    values = filter_values(spec["value"], op)
    if op == "contains":
        return "", f"contains(lower({text}), lower({sql_str(values[0])}))"

    if kind == "number":
        source = f"src_{side}"
        parsed = numbers.parse_query(source, column["sql"], spec["styles"][side], native_expr(column),
                                     keep=("__row",))
        join = f"LEFT JOIN ({parsed}) {alias} ON {alias}.__row = r.__row"
        value, state = f"{alias}.v", f"{alias}.st"
        literals = [f"'{t:f}'::{numbers.DECIMAL}" for t in spec["targets"]]
        blank = f"{state} = 1"
    elif kind == "date":
        join = ""
        stamp = dates.timestamp_sql(name, spec["orders"][side])
        whole_days = all((t.hour, t.minute, t.second) == (0, 0, 0) for t in spec["targets"])
        value = f"date_trunc('day', {stamp})" if whole_days else stamp
        literals = [f"TIMESTAMP '{t.isoformat(sep=' ')}'" for t in spec["targets"]]
        blank = dates.is_null_sql(name)
    else:
        join = ""
        value = text
        literals = [sql_str(v) for v in values]
        blank = f"{text} = ''"

    if op == "blank":
        return join, blank
    if op == "not_blank":
        return join, f"NOT ({blank})"
    if op in ("eq", "in"):
        return join, f"coalesce({value} IN ({', '.join(literals)}), false)"
    if op == "ne":
        return join, f"NOT coalesce({value} = {literals[0]}, false)"
    symbol = {"gt": ">", "ge": ">=", "lt": "<", "le": "<="}.get(op)
    if symbol is None:
        raise EngineError("Unknown filter", f"“{op}” is not a filter operator.")
    predicate = f"coalesce({value} {symbol} {literals[0]}, false)"
    if kind == "text":
        predicate = f"({text} <> '' AND {predicate})"
    return join, predicate


def filter_clause(prepared_filters: list[dict], side: str) -> tuple[str, str]:
    joins, predicates = [], []
    for spec in prepared_filters:
        join, predicate = filter_sql(spec, side, f"f{spec['index']}")
        joins.append(join)
        predicates.append(f"({predicate})")
    return " ".join(j for j in joins if j), " AND ".join(predicates) or "true"


def source_sql(prepared: Prepared, side: str) -> str:
    """The source rows with the measure parsed: __row, c*, v, st, pct, rnd."""
    info = prepared.sides[side]
    columns = ["__row"] + [c["sql"] for c in info.dataset.columns]
    if info.dataset.meta["format"] == "Excel":
        columns.append("__flags")
    if prepared.config.metric_kind == "count":
        return (f"(SELECT {', '.join(columns)}, 1::{numbers.DECIMAL} AS v, 0::TINYINT AS st, false AS pct, "
                f"false AS rnd FROM src_{side})")
    if info.metric is None:
        return (f"(SELECT {', '.join(columns)}, NULL::{numbers.DECIMAL} AS v, 1::TINYINT AS st, false AS pct, "
                f"false AS rnd FROM src_{side})")
    return "(" + numbers.parse_query(f"src_{side}", info.metric["sql"], info.style, native_expr(info.metric),
                                     keep=tuple(columns)) + ")"


def key_part_sql(column: str) -> str:
    text = trim_sql(column)
    return (f"CASE WHEN {in_list('coalesce(lower(' + text + '), ' + chr(39) * 2 + ')', KEY_NULL_TOKENS)} "
            f"THEN NULL ELSE {text} END")


def category_sql(column: str) -> str:
    return f"CASE WHEN coalesce({trim_sql(column)}, '') = '' THEN NULL ELSE {column} END"


def prepare(con, earlier: Dataset, later: Dataset, config: Config, job: Job) -> Prepared:
    """Needs src_earlier and src_later in ``con``; creates t_earlier and t_later."""
    sides = resolve_columns(earlier, later, config)
    job.say("Reading numbers")
    for side, (style, why, evidence) in decide_styles(con, sides, config).items():
        sides[side].style, sides[side].style_why, sides[side].style_evidence = style, why, evidence
    specs = []
    for index, raw in enumerate(config.filters):
        spec = _filter_spec(con, sides, config, earlier, later, raw, index)
        if spec:
            specs.append(spec)
    prepared = Prepared(config, sides, specs)

    for side in SIDES:
        job.check()
        info = sides[side]
        keys = [f"{key_part_sql('r.' + c['sql'])} AS k{i}" for i, c in enumerate(info.keys)]
        parts = [f"k{i}" for i in range(len(info.keys))]
        if not parts:
            key, display = "NULL::VARCHAR", "''"
        elif len(parts) == 1:
            key, display = "k0", "coalesce(k0, '')"
        else:
            # Length-prefixed, so ("a", "bc") and ("ab", "c") stay different keys.
            any_null = " OR ".join(f"{p} IS NULL" for p in parts)
            joined = " || ".join(f"length({p})::VARCHAR || ':' || {p}" for p in parts)
            key = f"CASE WHEN {any_null} THEN NULL ELSE {joined} END"
            display = "concat_ws(' \u00b7 ', " + ", ".join(f"coalesce({p}, '(blank)')" for p in parts) + ")"
        cats = [f"{category_sql('r.' + c['sql'])} AS cat{i}" if c else f"NULL::VARCHAR AS cat{i}"
                for i, c in enumerate(info.categories)]
        joins, predicate = filter_clause(specs, side)
        inner = ", ".join(["r.__row", "r.v AS m", "r.st", "r.pct", "r.rnd", *keys, *cats,
                           f"({predicate}) AS inscope"])
        outer = ", ".join(["__row", "m", "st", "pct", "rnd", f"{key} AS k", f"{display} AS kdisp", *parts,
                           *[f"cat{i}" for i in range(len(info.categories))], "inscope"])
        con.execute(f"CREATE OR REPLACE TABLE t_{side} AS SELECT {outer} FROM "
                    f"(SELECT {inner} FROM {source_sql(prepared, side)} r {joins})")
    return prepared


def independent_total(con, prepared: Prepared, side: str) -> tuple[Decimal, int]:
    """Total and in-scope row count straight from the source rows, not from t_*."""
    joins, predicate = filter_clause(prepared.filters, side)
    total, rows = con.execute(
        f"SELECT sum(r.v), count(*) FROM {source_sql(prepared, side)} r {joins} WHERE {predicate}").fetchone()
    return (total if total is not None else Decimal(0)), rows
