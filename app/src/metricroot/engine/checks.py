"""Data-quality checks. Each one says what was found, with the real numbers.

``rows`` (per side, SQL selecting source row numbers) or ``where`` (a condition
on ``records``) tells compare.py which records stand behind a check.
"""

from __future__ import annotations

from decimal import Decimal

from . import dates
from .db import Job
from .fmt import plain
from .prepare import SIDES, Prepared
from .text import ERROR_TOKENS, in_list, plural, trim_sql

NULL_SHARE_RISE = 0.05  # flagged when the blank share rises by 5 points or more
LOW_OVERLAP = 0.2
NO_OVERLAP = 0.05  # below this the files are not usefully two versions of one table
UNIT_PAIRS = 5  # matched records needed before calling something a unit change
MANY_CATEGORIES = 200
REJECT_CRITICAL_SHARE = 0.05
UNREADABLE_CRITICAL_SHARE = 0.2
SEVERITY_ORDER = {"critical": 0, "caution": 1, "info": 2}


def _check(check_id: str, severity: str, title: str, detail: str, count: int = 0, side: str = "",
           rows: dict | None = None, where: str | None = None) -> dict:
    return {"id": check_id, "severity": severity, "title": title, "detail": detail, "count": int(count),
            "side": side, "selection": check_id if rows or where else None, "rows": rows, "where": where}


def _clip(value, length: int = 60) -> str:
    text = str(value)
    return text if len(text) <= length else text[:length - 1].rstrip() + "\u2026"


def _listed(values, limit: int = 4) -> str:
    values = list(values)
    shown = ", ".join(f"\u201c{_clip(v)}\u201d" for v in values[:limit])
    return shown + (f" and {len(values) - limit:,} more" if len(values) > limit else "")


def _one(con, sql: str, params=None):
    return con.execute(sql, params or []).fetchone()


def ordered(found: list[dict]) -> list[dict]:
    return sorted(found, key=lambda c: SEVERITY_ORDER[c["severity"]])


def run(con, prepared: Prepared, job: Job) -> list[dict]:
    found: list[dict] = []
    for step in (_columns, _files, _reading, _values, _keys, _categories, _units):
        job.check()
        found += step(con, prepared)
    return found


def after(unexplained: Decimal, tolerance: Decimal, gaps: int, dims: list[dict]) -> list[dict]:
    """Checks on the arithmetic of the comparison itself."""
    out = []
    if abs(unexplained) > tolerance:
        out.append(_check("unexplained", "critical", "Part of the change is not explained",
                          f"{plain(unexplained)} of the change is not accounted for by any record. "
                          "Do not rely on the breakdown.", 0, "both"))
    if gaps:
        out.append(_check("accounting", "critical", "Some rows were counted twice or not at all",
                          f"{plural(gaps, 'source row')} did not end up in exactly one record. "
                          "This is a fault in Metricroot, not in your files.", gaps, "both"))
    for i, dim in enumerate(dims):
        if not dim["reconciles"]:
            out.append(_check(f"breakdown_{i}", "critical", f"The breakdown by {dim['column']} does not add up",
                              "Its parts do not match the totals taken directly from the files.",
                              dim["brokenValues"], "both"))
    return out


def _used(prepared: Prepared, side: str) -> dict[str, dict]:
    """Mapped columns that the comparison relies on, by role."""
    info = prepared.sides[side]
    out = {}
    for c in info.keys:
        out[c["name"]] = "key"
    if info.metric:
        out[info.metric["name"]] = "measure"
    for c in info.categories:
        if c:
            out.setdefault(c["name"], "category")
    return out


def _columns(con, prepared: Prepared) -> list[dict]:
    config = prepared.config
    earlier, later = (prepared.sides[s].dataset for s in SIDES)
    out = []
    for side, name in config.missing(earlier, later):
        out.append(_check(f"missing_{side}_{name}", "critical", f"\u201c{name}\u201d is missing from the {side} file",
                          "The comparison uses this column. Map it to another column or change the setup.", 1, side))
    mapped_e = {p["earlier"] for p in config.mapping}
    mapped_l = {p["later"] for p in config.mapping}
    only_e = [n for n in earlier.names if n not in mapped_e]
    only_l = [n for n in later.names if n not in mapped_l]
    if only_e or only_l:
        parts = []
        if only_e:
            parts.append(f"Only in the earlier file: {_listed(only_e)}.")
        if only_l:
            parts.append(f"Only in the later file: {_listed(only_l)}.")
        out.append(_check("unmapped_columns", "info", "Some columns are in one file only",
                          " ".join(parts) + " They are not compared.", len(only_e) + len(only_l), "both"))

    used = _used(prepared, "earlier")
    changed_used, changed_other = [], []
    for pair in config.mapping:
        a, b = earlier.column(pair["earlier"]), later.column(pair["later"])
        if not a or not b or a["type"] == b["type"] or "empty" in (a["type"], b["type"]):
            continue
        if {a["type"], b["type"]} <= {"integer", "decimal"}:
            continue
        text = f"\u201c{pair['earlier']}\u201d was {a['typeLabel'].lower()}, now {b['typeLabel'].lower()}"
        (changed_used if pair["earlier"] in used else changed_other).append(text)
    for ident, severity, items in (("type_changed", "caution", changed_used),
                                   ("type_changed_other", "info", changed_other)):
        if items:
            out.append(_check(ident, severity, "A column changed type between the files",
                              "; ".join(items[:5]) + ".", len(items), "both"))
    return out


def _files(con, prepared: Prepared) -> list[dict]:
    e, l = (prepared.sides[s].dataset.meta for s in SIDES)
    out = []
    if e["sha256"] == l["sha256"] and e["sheet"] == l["sheet"]:
        out.append(_check("identical_files", "caution", "Both files are identical",
                          "The earlier and later file have exactly the same contents. Was the same file "
                          "chosen twice?", 1, "both"))
    if e["rowCount"] >= 10 and l["rowCount"] < 0.5 * e["rowCount"]:
        out.append(_check("row_collapse", "caution", "The later file has far fewer rows",
                          f"{l['rowCount']:,} rows against {e['rowCount']:,} before. An export may have been "
                          "cut short.", e["rowCount"] - l["rowCount"], "later"))

    for side in SIDES:
        dataset = prepared.sides[side].dataset
        column = next((c for c in dataset.columns if c["type"] == "date"), None)
        if side != "earlier" or column is None:
            continue
        other_name = prepared.config.later_name(column["name"])
        other = prepared.sides["later"].dataset.column(other_name) if other_name else None
        if other is None or other["type"] != "date":
            continue
        latest = []
        for s, c in (("earlier", column), ("later", other)):
            order = dates.day_first(con, f"src_{s}", c["sql"])
            latest.append(_one(con, f"SELECT max({dates.timestamp_sql(c['sql'], order)}) FROM src_{s}")[0])
        if latest[0] and latest[1] and latest[0] > latest[1]:
            out.append(_check("swapped", "info", "The files may be the wrong way round",
                              f"The latest {column['name']} is {latest[0].date().isoformat()} in the earlier "
                              f"file and {latest[1].date().isoformat()} in the later one.", 1, "both"))
    return out


def _reading(con, prepared: Prepared) -> list[dict]:
    out = []
    for side in SIDES:
        meta = prepared.sides[side].dataset.meta
        notes = meta["notes"]
        where = f"the {side} file"
        if notes["rejected"]:
            total = meta["rowCount"] + notes["rejected"]
            severity = "critical" if notes["rejected"] / total > REJECT_CRITICAL_SHARE else "caution"
            example = _one(con, f"SELECT __row, reason FROM rejects_{side} ORDER BY __row LIMIT 1")
            out.append(_check(
                f"rejected_{side}", severity,
                f"{plural(notes['rejected'], 'line')} in {where} could not be read",
                (f"Row {example[0]:,} {example[1]}. " if example else "")
                + "These lines are listed but are in neither total.",
                notes["rejected"], side, where=f"cls = 'rejected' AND {side[0]}_row IS NOT NULL"))
        if notes["encodingFallback"]:
            out.append(_check(f"encoding_{side}", "caution", f"{where.capitalize()} is not UTF-8",
                              f"It was read as {meta['encoding']}. Check that accented letters and currency "
                              "signs look right.", 1, side))
        if notes["uncalculated"]:
            out.append(_check(
                f"uncalculated_{side}", "caution",
                f"{plural(notes['uncalculated'], 'formula')} in {where} had no saved value",
                "Open the workbook in Excel, let it calculate, save it and compare again.",
                notes["uncalculated"], side, rows={side: _token_rows(prepared, side, ("#uncalculated!",))}))
        if notes["preambleCount"]:
            first = notes["preamble"][0]["text"] if notes["preamble"] else ""
            out.append(_check(f"preamble_{side}", "info",
                              f"{plural(notes['preambleCount'], 'line')} above the column names in {where} "
                              f"{'was' if notes['preambleCount'] == 1 else 'were'} skipped",
                              f"Column names were taken from row {meta['headerRow']}. Skipped: \u201c{first[:80]}\u201d.",
                              notes["preambleCount"], side))
        if notes["blankRows"]:
            out.append(_check(f"blank_rows_{side}", "info",
                              f"{plural(notes['blankRows'], 'empty row')} in {where}",
                              "They hold no values and were skipped.", notes["blankRows"], side))
        if notes["trimmedRows"]:
            out.append(_check(f"extra_fields_{side}", "info",
                              f"{plural(notes['trimmedRows'], 'line')} in {where} had empty extra fields",
                              "Only empty values were dropped from the end of these lines.",
                              notes["trimmedRows"], side))
        if notes["multilineRows"]:
            numbers = ", ".join(str(n) for n in notes["multilineRowNumbers"])
            out.append(_check(f"multiline_{side}", "info",
                              f"{plural(notes['multilineRows'], 'row')} in {where} span more than one line",
                              "Quoted values contain line breaks. Row numbers count records, not lines.",
                              notes["multilineRows"], side,
                              rows={side: f"SELECT unnest([{numbers}]::BIGINT[])"} if numbers else None))
        if notes["renamedColumns"]:
            out.append(_check(f"renamed_{side}", "info", f"Repeated column names in {where}",
                              f"{_listed(notes['renamedColumns'])} appeared more than once; later copies were "
                              "numbered.", len(notes["renamedColumns"]), side))
    return out


def _token_rows(prepared: Prepared, side: str, tokens) -> str:
    columns = [c["sql"] for c in prepared.sides[side].dataset.columns]
    condition = " OR ".join(in_list(f"lower({trim_sql(c)})", tokens) for c in columns)
    return f"SELECT __row FROM src_{side} WHERE {condition}"


def _values(con, prepared: Prepared) -> list[dict]:
    config = prepared.config
    out = []
    for side in SIDES:
        info = prepared.sides[side]
        where = f"the {side} file"
        mapped = {p["earlier" if side == "earlier" else "later"] for p in config.mapping}
        error_columns = [c for c in info.dataset.columns if c["name"] in mapped]
        if error_columns:
            tokens = [t for t in ERROR_TOKENS if t != "#uncalculated!"]
            parts = [f"count(*) FILTER ({in_list('lower(' + trim_sql(c['sql']) + ')', tokens)})"
                     for c in error_columns]
            counts = _one(con, f"SELECT {', '.join(parts)} FROM src_{side}")
            total = sum(counts)
            if total:
                names = [c["name"] for c, n in zip(error_columns, counts) if n]
                out.append(_check(f"error_cells_{side}", "caution",
                                  f"{plural(total, 'spreadsheet error value')} in {where}",
                                  f"Values such as #REF! or #DIV/0! in {_listed(names)}. In the measure they "
                                  "cannot be read; in a matching column they leave the row without a key.",
                                  total, side, rows={side: _token_rows(prepared, side, tokens)}))
        if config.metric_kind != "sum" or info.metric is None:
            continue
        name = info.metric["name"]
        total, unreadable, nulls, rounded, percent, outside = _one(con, f"""
            SELECT count(*), count(*) FILTER (st = 2), count(*) FILTER (st = 1), count(*) FILTER (rnd),
                   count(*) FILTER (pct), count(*) FILTER (st = 2 AND NOT inscope) FROM t_{side}""")
        if unreadable:
            examples = [r[0] for r in con.execute(f"""
                SELECT DISTINCT r.{info.metric['sql']} FROM src_{side} r JOIN t_{side} t USING (__row)
                WHERE t.st = 2 ORDER BY 1 LIMIT 4""").fetchall()]
            severity = "critical" if unreadable > UNREADABLE_CRITICAL_SHARE * total else "caution"
            extra = f" {plural(outside, 'of them is', 'of them are')} outside the filters." if outside else ""
            out.append(_check(
                f"unreadable_{side}", severity,
                f"{plural(unreadable, 'value')} in \u201c{name}\u201d in {where} "
                f"{'is' if unreadable == 1 else 'are'} not a number",
                f"For example {_listed(examples)}. They count as 0 and their records are listed as uncertain."
                + extra, unreadable, side, rows={side: f"SELECT __row FROM t_{side} WHERE st = 2"}))
        if nulls:
            out.append(_check(f"blank_measure_{side}", "info",
                              f"{plural(nulls, 'row')} in {where} {'has' if nulls == 1 else 'have'} no {name}",
                              "A blank counts as 0 in the total.", nulls, side,
                              rows={side: f"SELECT __row FROM t_{side} WHERE st = 1"}))
        if rounded:
            out.append(_check(f"rounded_{side}", "info",
                              f"{plural(rounded, 'value')} in {where} had more than 10 decimal places",
                              "They were rounded to 10 places. This is usual for numbers stored as floating point.",
                              rounded, side, rows={side: f"SELECT __row FROM t_{side} WHERE rnd"}))
        if percent:
            out.append(_check(f"percent_{side}", "info", f"{plural(percent, 'value')} in {where} with a % sign",
                              "The number is used as written: 12% counts as 12.", percent, side,
                              rows={side: f"SELECT __row FROM t_{side} WHERE pct"}))
        label = {"en": "1,234.56", "eu": "1.234,56"}[info.style]
        if info.style_why == "assumed":
            evidence = info.style_evidence
            out.append(_check(
                f"number_format_{side}", "caution", f"Number format in {where} is ambiguous",
                f"Values such as {'1,234' if evidence['amb_comma'] else '1.234'} can be read two ways. "
                f"Metricroot read them in the style {label}. Change \u201cNumbers\u201d in the setup if that is wrong.",
                evidence["amb_comma"] + evidence["amb_dot"], side))
        elif info.style_why == "mixed":
            evidence = info.style_evidence
            out.append(_check(
                f"number_format_{side}", "caution", f"Two number formats in {where}",
                f"{evidence['en_only']:,} values only make sense as 1,234.56 and {evidence['eu_only']:,} only as "
                f"1.234,56. Read as {label}; the others are unreadable.",
                min(evidence["en_only"], evidence["eu_only"]), side))

    if config.metric_kind == "sum" and all(prepared.sides[s].metric for s in SIDES) and prepared.has_key:
        name = config.metric_column
        flips = _one(con, f"""
            SELECT count(*) FROM {_matched_sql()} WHERE (e_st = 1 AND l_st = 0 AND l_m = 0)
               OR (l_st = 1 AND e_st = 0 AND e_m = 0)""")[0]
        if flips:
            out.append(_check("null_zero", "info",
                              f"{plural(flips, 'record')} went from blank to 0 or back in \u201c{name}\u201d",
                              "This has no effect on the total and is not counted as a change.", flips, "both",
                              rows={s: f"SELECT {s[0]}_row FROM {_matched_sql()} WHERE (e_st = 1 AND l_st = 0 "
                                       f"AND l_m = 0) OR (l_st = 1 AND e_st = 0 AND e_m = 0)" for s in SIDES}))

    used = _used(prepared, "earlier")
    rises: list[tuple[str, str, int, float, float]] = []
    earlier, later = (prepared.sides[s].dataset for s in SIDES)
    for pair in config.mapping:
        a, b = earlier.column(pair["earlier"]), later.column(pair["later"])
        if not a or not b:
            continue
        before = a["nullCount"] / max(1, earlier.meta["rowCount"])
        now = b["nullCount"] / max(1, later.meta["rowCount"])
        if now - before >= NULL_SHARE_RISE:
            rises.append((pair["earlier"], b["sql"], b["nullCount"], before, now))
    for name, column, count, before, now in rises:
        severity = "caution" if name in used else "info"
        out.append(_check(f"null_share_{name}", severity, f"\u201c{name}\u201d is blank far more often",
                          f"Blank in {now:.0%} of rows, up from {before:.0%} (flagged when the share rises by "
                          f"{NULL_SHARE_RISE * 100:.0f} points or more).", count, "later",
                          rows={"later": f"SELECT __row FROM src_later WHERE coalesce({trim_sql(column)}, '') = ''"}))
    return out


def _matched_sql() -> str:
    """Rows paired on a key that is unique and present in both files."""
    return """(SELECT e.__row AS e_row, l.__row AS l_row, e.m AS e_m, l.m AS l_m, e.st AS e_st, l.st AS l_st
        FROM (SELECT * FROM t_earlier QUALIFY count(*) OVER (PARTITION BY k) = 1) e
        JOIN (SELECT * FROM t_later QUALIFY count(*) OVER (PARTITION BY k) = 1) l ON e.k = l.k
        WHERE e.inscope AND l.inscope)"""


def _keys(con, prepared: Prepared) -> list[dict]:
    out = []
    in_scope = [_one(con, f"SELECT count(*) FROM t_{s} WHERE inscope")[0] for s in SIDES]
    if prepared.filters and not any(in_scope):
        out.append(_check("empty_scope", "critical", "The filters leave no rows",
                          "No row in either file meets every filter.", 0, "both"))
    if not prepared.has_key:
        return out
    key_text = " and ".join(f"\u201c{k}\u201d" for k in prepared.config.keys)
    for side in SIDES:
        where = f"the {side} file"
        rows, keys = _one(con, f"""SELECT coalesce(sum(n), 0), count(*) FROM
            (SELECT k, count(*) AS n FROM t_{side} WHERE k IS NOT NULL GROUP BY k HAVING count(*) > 1)""")
        total = _one(con, f"SELECT count(*) FROM t_{side}")[0]
        if keys:
            examples = [r[0] for r in con.execute(f"""SELECT any_value(kdisp) FROM t_{side} WHERE k IS NOT NULL
                GROUP BY k HAVING count(*) > 1 ORDER BY 1 LIMIT 3""").fetchall()]
            dup = f"SELECT k FROM t_{side} WHERE k IS NOT NULL GROUP BY k HAVING count(*) > 1"
            out.append(_check(
                f"duplicate_keys_{side}", "critical" if rows > total / 2 else "caution",
                f"{plural(keys, 'key')} {'appears' if keys == 1 else 'appear'} more than once in {where}",
                f"{int(rows):,} rows share {_listed(examples, 3)}. Rows with a repeated key are never paired; "
                "they are listed as uncertain, from both files.", rows, side,
                rows={s: f"SELECT __row FROM t_{s} WHERE k IN ({dup})" for s in SIDES}))
        nulls = _one(con, f"SELECT count(*) FROM t_{side} WHERE k IS NULL")[0]
        if nulls:
            out.append(_check(
                f"null_keys_{side}", "critical" if nulls > total / 2 else "caution",
                f"{plural(nulls, 'row')} in {where} {'has' if nulls == 1 else 'have'} no key",
                f"{key_text} is blank, NULL or an error. These rows cannot be matched and are listed as uncertain.",
                nulls, side, rows={side: f"SELECT __row FROM t_{side} WHERE k IS NULL"}))

    distinct_e, distinct_l, shared = _one(con, """
        WITH e AS (SELECT DISTINCT k FROM t_earlier WHERE k IS NOT NULL),
             l AS (SELECT DISTINCT k FROM t_later WHERE k IS NOT NULL)
        SELECT (SELECT count(*) FROM e), (SELECT count(*) FROM l),
               (SELECT count(*) FROM e SEMI JOIN l USING (k))""")
    smaller = min(distinct_e, distinct_l)
    if smaller and shared / smaller < LOW_OVERLAP:
        examples = [r[0] for s in SIDES for r in con.execute(
            f"SELECT kdisp FROM t_{s} WHERE k IS NOT NULL ORDER BY __row LIMIT 1").fetchall()]
        detail = (f"{shared:,} of {smaller:,} keys appear in both files"
                  + (f" (for example \u201c{examples[0]}\u201d earlier, \u201c{examples[1]}\u201d later)" if len(examples) == 2 else "")
                  + ". These may not be two versions of the same data, or the wrong column is used to match. "
                    "If each file only covers its own period, every record will look new or removed.")
        out.append(_check("key_overlap", "critical" if shared / smaller < NO_OVERLAP else "caution",
                          "No key appears in both files" if not shared else "Very few keys appear in both files",
                          detail, shared, "both"))
    return out


def _categories(con, prepared: Prepared) -> list[dict]:
    out = []
    for i, name in enumerate(prepared.config.categories):
        if any(prepared.sides[s].categories[i] is None for s in SIDES):
            continue
        union = (f"SELECT cat{i} AS v FROM t_earlier WHERE inscope UNION ALL "
                 f"SELECT cat{i} AS v FROM t_later WHERE inscope")
        normal = f"lower(regexp_replace({trim_sql('v')}, '\\s+', ' ', 'g'))"
        # Each different value is normalised once, not once per row.
        variants = con.execute(f"""SELECT {normal} AS n, list(v ORDER BY v) AS vs
            FROM (SELECT DISTINCT v FROM ({union}) WHERE v IS NOT NULL)
            GROUP BY n HAVING count(*) > 1 ORDER BY n""").fetchall()
        if variants:
            examples = [" / ".join(f"\u201c{v}\u201d" for v in vs[:3]) for _, vs in variants[:3]]
            listed = ", ".join("'" + v.replace("'", "''") + "'" for _, vs in variants for v in vs)
            out.append(_check(
                f"category_variants_{i}", "caution",
                f"\u201c{name}\u201d has values that differ only in capitals or spaces",
                f"{'; '.join(examples)}. They are treated as different, so a record can look as if it moved.",
                len(variants), "both",
                rows={s: f"SELECT __row FROM t_{s} WHERE cat{i} IN ({listed})" for s in SIDES}))
        distinct = _one(con, f"SELECT count(DISTINCT v) FROM ({union})")[0]
        if distinct > MANY_CATEGORIES:
            out.append(_check(f"many_categories_{i}", "info", f"\u201c{name}\u201d has {distinct:,} different values",
                              "Only the largest are shown one by one.", distinct, "both"))
    return out


def _units(con, prepared: Prepared) -> list[dict]:
    """Most matched values differing by one constant factor, such as 100x."""
    if (prepared.config.metric_kind != "sum" or not prepared.has_key
            or not all(prepared.sides[s].metric for s in SIDES)):
        return []
    base = f"(SELECT *, round(l_m::DOUBLE / e_m::DOUBLE, 6) AS ratio FROM {_matched_sql()} " \
           "WHERE e_st = 0 AND l_st = 0 AND e_m <> 0 AND l_m <> 0)"
    top = con.execute(f"""SELECT ratio, count(*), sum(count(*)) OVER () FROM {base}
        GROUP BY ratio ORDER BY count(*) DESC, ratio LIMIT 1""").fetchone()
    if not top:
        return []
    ratio, count, total = top
    if ratio == 1 or count < UNIT_PAIRS or count <= total / 2:
        return []
    scale = abs(ratio) if abs(ratio) >= 1 else (1 / abs(ratio) if ratio else 0)
    power = any(abs(scale - p) < p * 1e-4 for p in (10, 100, 1000, 10000, 100000, 1000000))
    if abs(ratio) >= 1:
        factor = f"\u00d7{ratio:,.6g}"
    else:
        factor = f"\u00f7{1 / ratio:,.6g}" if ratio else "\u00d70"
    title = "This looks like a change of unit" if power else "Most matched values changed by the same factor"
    detail = (f"{count:,} of {int(total):,} matched records have {prepared.config.metric_column} {factor}. "
              + ("Check whether one file is in cents, thousands or another unit."
                 if power else "Check whether a price list, rate or currency was applied to everything."))
    where = f"SELECT {{row}} FROM {base} WHERE ratio = {ratio!r}::DOUBLE"
    return [_check("unit_change", "critical" if power else "caution", title, detail, count, "both",
                   rows={"earlier": where.format(row="e_row"), "later": where.format(row="l_row")})]
