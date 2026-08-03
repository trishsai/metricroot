"""The comparison: classify every record, reconcile, break down by category."""

from __future__ import annotations

import contextlib
import json
import os
from decimal import Decimal
from pathlib import Path

from . import APP_VERSION, ENGINE_VERSION, checks as checks_module, verdict as verdict_module
from .config import Config, require_runnable
from .dataset import Dataset
from .db import Job, connect, sql_str
from .errors import Cancelled
from .fmt import decimal_places, plain
from .prepare import SIDES, Prepared, independent_total, prepare

ANALYSIS_NAME = "analysis.duckdb"
CLASSES = ["new", "removed", "changed", "moved", "entered_filter", "left_filter", "uncertain"]
COMPONENTS = ["new", "removed", "changed", "moved_in", "moved_out", "entered_filter", "left_filter", "uncertain"]
NOT_AFFECTED = ("unchanged", "excluded", "rejected")
AFFECTED_SQL = "cls NOT IN ('unchanged', 'excluded', 'rejected')"


def load_sources(con, earlier: Dataset, later: Dataset, as_views: bool = False) -> None:
    """src_earlier/src_later (and rejects_*) from the two imported files."""
    for side, dataset in zip(SIDES, (earlier, later)):
        con.execute(f"ATTACH {sql_str(dataset.db_path)} AS in_{side} (READ_ONLY)")
        kind = "VIEW" if as_views else "TABLE"
        con.execute(f"CREATE {kind} src_{side} AS SELECT * FROM in_{side}.raw")
        con.execute(f"CREATE {kind} rejects_{side} AS SELECT * FROM in_{side}.rejects")
        if not as_views:
            con.execute(f"DETACH in_{side}")


def classify(con, prepared: Prepared, job: Job) -> None:
    """Create ``records``: exactly one class for every source row (or pair)."""
    n = len(prepared.config.categories)
    cats = range(n)
    job.say("Matching records")
    con.execute("""CREATE OR REPLACE TABLE dup_keys AS
        SELECT k FROM t_earlier WHERE k IS NOT NULL GROUP BY k HAVING count(*) > 1
        UNION SELECT k FROM t_later WHERE k IS NOT NULL GROUP BY k HAVING count(*) > 1""")
    for side in SIDES:
        con.execute(f"""CREATE OR REPLACE TABLE p_{side} AS
            SELECT * FROM t_{side} t WHERE t.k IS NOT NULL
            AND NOT EXISTS (SELECT 1 FROM dup_keys d WHERE d.k = t.k)""")

    def side_columns(prefix: str, alias: str | None) -> str:
        """e_row, e_m, ... from table alias, or NULLs when the side is absent."""
        if alias is None:
            typed = [("row", "BIGINT"), ("m", "DECIMAL(38,10)"), ("st", "TINYINT"), ("in", "BOOLEAN")]
            columns = [f"NULL::{t} AS {prefix}_{c}" for c, t in typed]
            columns += [f"NULL::VARCHAR AS {prefix}c{i}" for i in cats]
        else:
            columns = [f"{alias}.__row AS {prefix}_row", f"{alias}.m AS {prefix}_m", f"{alias}.st AS {prefix}_st",
                       f"{alias}.inscope AS {prefix}_in"]
            columns += [f"{alias}.cat{i} AS {prefix}c{i}" for i in cats]
        return ", ".join(columns)

    solo = []
    for side, mine, other in (("earlier", "e", "l"), ("later", "l", "e")):
        columns = {mine: side_columns(mine, "t"), other: side_columns(other, None)}
        solo.append(f"""SELECT t.kdisp AS kdisp, {columns['e']}, {columns['l']},
            CASE WHEN t.k IS NULL THEN 'null_key' ELSE 'duplicate_key' END AS solo
            FROM t_{side} t WHERE t.k IS NULL OR EXISTS (SELECT 1 FROM dup_keys d WHERE d.k = t.k)""")
    paired = f"""SELECT coalesce(l.kdisp, e.kdisp) AS kdisp, {side_columns('e', 'e')}, {side_columns('l', 'l')},
        NULL::VARCHAR AS solo FROM p_earlier e FULL OUTER JOIN p_later l ON e.k = l.k"""
    union = " UNION ALL ".join([paired, *solo])

    differs = " OR ".join(f"ec{i} IS DISTINCT FROM lc{i}" for i in cats) or "false"
    cls = f"""CASE
        WHEN NOT coalesce(e_in, false) AND NOT coalesce(l_in, false) THEN 'excluded'
        WHEN solo IS NOT NULL THEN 'uncertain'
        WHEN (coalesce(e_in, false) AND e_st = 2) OR (coalesce(l_in, false) AND l_st = 2) THEN 'uncertain'
        WHEN e_row IS NULL THEN 'new'
        WHEN l_row IS NULL THEN 'removed'
        WHEN e_in AND NOT l_in THEN 'left_filter'
        WHEN l_in AND NOT e_in THEN 'entered_filter'
        WHEN {differs} THEN 'moved'
        WHEN coalesce(e_m, 0) <> coalesce(l_m, 0) THEN 'changed'
        ELSE 'unchanged' END"""
    effect = ("((CASE WHEN coalesce(l_in, false) THEN coalesce(l_m, 0) ELSE 0 END) - "
              "(CASE WHEN coalesce(e_in, false) THEN coalesce(e_m, 0) ELSE 0 END))::DECIMAL(38,10)")
    cat_columns = "".join(f", ec{i}, lc{i}" for i in cats)
    con.execute(f"""CREATE OR REPLACE TABLE records AS
        SELECT coalesce(2 * l_row, 2 * e_row + 1) AS rid, cls,
               coalesce(solo, CASE WHEN cls = 'uncertain' THEN 'unreadable' ELSE '' END) AS reason,
               kdisp, e_row, l_row, e_m, l_m, e_st, l_st, e_in, l_in, {effect} AS effect{cat_columns}
        FROM (SELECT *, {cls} AS cls FROM ({union}))""")

    # Lines that could not be read are listed, but belong to no total.
    nulls = "".join(", NULL, NULL" for _ in cats)
    for side, offset in (("earlier", 1), ("later", 0)):
        e_row, l_row = ("__row", "NULL") if side == "earlier" else ("NULL", "__row")
        con.execute(f"""INSERT INTO records
            SELECT -(2 * __row + {offset}), 'rejected', reason, left(raw, 200), {e_row}, {l_row},
                   NULL, NULL, NULL, NULL, false, false, 0{nulls}
            FROM rejects_{side}""")
    con.execute("DROP TABLE p_earlier; DROP TABLE p_later; DROP TABLE dup_keys")


def accounting_gaps(con) -> int:
    """Source rows that are not in exactly one record. Always 0 unless there is a bug."""
    gaps = 0
    for side, column in (("earlier", "e_row"), ("later", "l_row")):
        rows = con.execute(f"SELECT count(*) FROM t_{side}").fetchone()[0]
        used, distinct = con.execute(
            f"SELECT count({column}), count(DISTINCT {column}) FROM records WHERE cls <> 'rejected'").fetchone()
        gaps += abs(rows - used) + abs(used - distinct)
    return gaps


def category_contributions(i: int, where: str = AFFECTED_SQL) -> str:
    """One row per (record, category value, component) with its amount."""
    base = f"(SELECT * FROM records WHERE {where})"
    e_value = "coalesce(e_m, 0)"
    l_value = "coalesce(l_m, 0)"
    zero = "::DECIMAL(38,10)"
    return f"""
        SELECT rid, lc{i} AS v, 'new' AS comp, ({l_value}){zero} AS amount FROM {base} WHERE cls = 'new'
        UNION ALL SELECT rid, ec{i}, 'removed', (-{e_value}){zero} FROM {base} WHERE cls = 'removed'
        UNION ALL SELECT rid, lc{i}, 'changed', ({l_value} - {e_value}){zero} FROM {base}
            WHERE cls IN ('changed', 'moved') AND ec{i} IS NOT DISTINCT FROM lc{i} AND {l_value} <> {e_value}
        UNION ALL SELECT rid, lc{i}, 'moved_in', ({l_value}){zero} FROM {base}
            WHERE cls = 'moved' AND ec{i} IS DISTINCT FROM lc{i}
        UNION ALL SELECT rid, ec{i}, 'moved_out', (-{e_value}){zero} FROM {base}
            WHERE cls = 'moved' AND ec{i} IS DISTINCT FROM lc{i}
        UNION ALL SELECT rid, lc{i}, 'entered_filter', ({l_value}){zero} FROM {base} WHERE cls = 'entered_filter'
        UNION ALL SELECT rid, ec{i}, 'left_filter', (-{e_value}){zero} FROM {base} WHERE cls = 'left_filter'
        UNION ALL SELECT rid, lc{i}, 'uncertain', ({l_value}){zero} FROM {base} WHERE cls = 'uncertain' AND l_in
        UNION ALL SELECT rid, ec{i}, 'uncertain', (-{e_value}){zero} FROM {base} WHERE cls = 'uncertain' AND e_in
    """


def break_down(con, prepared: Prepared, total_delta: Decimal, job: Job) -> list[dict]:
    """cat_values / cat_components tables; returns one reconciliation flag per column."""
    con.execute("""CREATE OR REPLACE TABLE cat_values(dim INTEGER, key VARCHAR, blank BOOLEAN,
                   earlier DECIMAL(38,10), later DECIMAL(38,10), delta DECIMAL(38,10), records BIGINT)""")
    con.execute("""CREATE OR REPLACE TABLE cat_components(dim INTEGER, key VARCHAR, comp VARCHAR,
                   delta DECIMAL(38,10), records BIGINT)""")
    results = []
    for i, name in enumerate(prepared.config.categories):
        job.say(f"Breaking down by {name}")
        con.execute(f"CREATE OR REPLACE TEMP TABLE contrib AS {category_contributions(i)}")
        con.execute(f"""INSERT INTO cat_components
            SELECT {i}, coalesce(v, ''), comp, sum(amount), count(DISTINCT rid) FROM contrib GROUP BY v, comp""")
        # The sums on the left come from each snapshot on its own.
        con.execute(f"""INSERT INTO cat_values
            WITH e AS (SELECT coalesce(cat{i}, '') AS key, coalesce(sum(m), 0) AS total FROM t_earlier
                       WHERE inscope GROUP BY 1),
                 l AS (SELECT coalesce(cat{i}, '') AS key, coalesce(sum(m), 0) AS total FROM t_later
                       WHERE inscope GROUP BY 1),
                 c AS (SELECT coalesce(v, '') AS key, count(DISTINCT rid) AS records FROM contrib GROUP BY 1),
                 keys AS (SELECT key FROM e UNION SELECT key FROM l UNION SELECT key FROM c)
            SELECT {i}, keys.key, keys.key = '', coalesce(e.total, 0), coalesce(l.total, 0),
                   coalesce(l.total, 0) - coalesce(e.total, 0), coalesce(c.records, 0)
            FROM keys LEFT JOIN e USING (key) LEFT JOIN l USING (key) LEFT JOIN c USING (key)""")
        broken = con.execute(f"""
            SELECT count(*) FROM (SELECT v.key FROM cat_values v
              LEFT JOIN (SELECT key, sum(delta) AS total FROM cat_components WHERE dim = {i} GROUP BY key) c
              USING (key) WHERE v.dim = {i} AND v.delta <> coalesce(c.total, 0))""").fetchone()[0]
        summed = con.execute(f"SELECT coalesce(sum(delta), 0) FROM cat_values WHERE dim = {i}").fetchone()[0]
        results.append({"column": name, "reconciles": not broken and summed == total_delta,
                        "brokenValues": broken,
                        "values": con.execute(f"SELECT count(*) FROM cat_values WHERE dim = {i}").fetchone()[0]})
    con.execute("DROP TABLE IF EXISTS contrib")
    return results


def _record_check_rows(con, found: list[dict]) -> None:
    con.execute("CREATE OR REPLACE TABLE check_rows(check_id VARCHAR, rid BIGINT)")
    for check in found:
        rows = check.pop("rows", None)
        where = check.pop("where", None)
        clauses = []
        if where:
            clauses.append(f"({where})")
        for side, column in (("earlier", "e_row"), ("later", "l_row")):
            if rows and rows.get(side):
                clauses.append(f"{column} IN ({rows[side]})")
        if clauses:
            con.execute(f"INSERT INTO check_rows SELECT {sql_str(check['id'])}, rid FROM records "
                        f"WHERE {' OR '.join(clauses)}")
        check["hasRows"] = bool(clauses) and con.execute(
            "SELECT count(*) FROM check_rows WHERE check_id = ?", [check["id"]]).fetchone()[0] > 0


def compare(earlier: Dataset, later: Dataset, config: Config, run_dir: Path, job: Job | None = None,
            after_classify=None) -> dict:
    """Run the comparison into ``run_dir``/analysis.duckdb and return its outcome.

    ``after_classify`` exists for tests that need to damage the joined table and
    see the reconciliation fail.
    """
    job = job or Job()
    require_runnable(config, earlier, later)
    run_dir.mkdir(parents=True, exist_ok=True)
    path = run_dir / ANALYSIS_NAME
    partial = run_dir / f"{ANALYSIS_NAME}.part"
    for stale in (partial, path, Path(f"{partial}.wal")):
        with contextlib.suppress(FileNotFoundError):
            stale.unlink()
    con = connect(partial, temp_dir=run_dir / "tmp")
    done = False
    try:
        with job.watch(con):
            job.say("Loading both files")
            load_sources(con, earlier, later)
            prepared = prepare(con, earlier, later, config, job)
            classify(con, prepared, job)
            if after_classify:
                after_classify(con)

            job.say("Reconciling totals")
            earlier_total, earlier_rows = independent_total(con, prepared, "earlier")
            later_total, later_rows = independent_total(con, prepared, "later")
            delta = later_total - earlier_total
            found = dict((cls, (count, total)) for cls, count, total in con.execute(
                f"SELECT cls, count(*), sum(effect) FROM records WHERE {AFFECTED_SQL} GROUP BY cls").fetchall())
            buckets = [{"id": cls, "count": found.get(cls, (0, 0))[0],
                        "effect": found.get(cls, (0, Decimal(0)))[1]} for cls in CLASSES]
            unexplained = delta - sum((b["effect"] for b in buckets), Decimal(0))
            gaps = accounting_gaps(con)
            dims = break_down(con, prepared, delta, job)

            job.say("Checking the data")
            found_checks = checks_module.run(con, prepared, job)
            tolerance = Decimal(config.tolerance)
            found_checks += checks_module.after(unexplained, tolerance, gaps, dims)
            found_checks = checks_module.ordered(found_checks)
            _record_check_rows(con, found_checks)

            uncertain = next(b["count"] for b in buckets if b["id"] == "uncertain")
            judged = verdict_module.decide(found_checks, unexplained, tolerance, uncertain)
            places = 0 if config.metric_kind == "count" else decimal_places(con)
            affected = sum(b["count"] for b in buckets)
            outcome = {
                "appVersion": APP_VERSION, "engineVersion": ENGINE_VERSION,
                "duckdbVersion": con.execute("SELECT library_version FROM pragma_version()").fetchone()[0],
                "totals": {"earlier": plain(earlier_total), "later": plain(later_total), "delta": plain(delta),
                           "unexplained": plain(unexplained), "tolerance": plain(tolerance)},
                "rows": {"earlier": earlier.meta["rowCount"], "later": later.meta["rowCount"],
                         "earlierInScope": earlier_rows, "laterInScope": later_rows},
                "affected": affected,
                "buckets": [{**b, "effect": plain(b["effect"])} for b in buckets],
                "dimensions": dims,
                "checks": found_checks,
                "verdict": judged,
                "reconciles": abs(unexplained) <= tolerance and all(d["reconciles"] for d in dims) and not gaps,
                "numberStyles": {s: prepared.sides[s].style for s in SIDES},
                "decimals": places,
            }
            meta = {
                "outcome": outcome, "config": config.to_dict(),
                "files": {s: _file_meta(prepared.sides[s].dataset) for s in SIDES},
            }
            con.execute("CREATE TABLE meta(json VARCHAR)")
            con.execute("INSERT INTO meta VALUES (?)", [json.dumps(meta)])
            con.execute("DROP TABLE t_earlier; DROP TABLE t_later")
            con.execute("CHECKPOINT")
        done = True
    except Exception:
        if job.cancelled:
            raise Cancelled() from None
        raise
    finally:
        con.close()
        if not done:
            for stale in (partial, Path(f"{partial}.wal")):
                with contextlib.suppress(OSError):
                    stale.unlink()
    os.replace(partial, path)
    return outcome


def _file_meta(dataset: Dataset) -> dict:
    meta = dataset.meta
    return {
        "fileName": meta["fileName"], "sha256": meta["sha256"], "size": meta["size"], "format": meta["format"],
        "snapshot": meta["snapshot"], "encoding": meta["encoding"], "delimiter": meta["delimiter"],
        "sheet": meta["sheet"], "headerRow": meta["headerRow"], "rowCount": meta["rowCount"],
        "importedAt": meta["importedAt"],
        "schema": [{"name": c["name"], "type": c["type"], "sql": c["sql"], "source": c["source"],
                    "native": c["native"]} for c in meta["columns"]],
    }


def preflight(earlier: Dataset, later: Dataset, config: Config, job: Job | None = None,
              temp_dir: Path | None = None) -> list[dict]:
    """The checks that can be made before running, for the setup page."""
    job = job or Job()
    con = connect(temp_dir=temp_dir)
    try:
        with job.watch(con):
            load_sources(con, earlier, later, as_views=True)
            prepared = prepare(con, earlier, later, config, job)
            found = checks_module.ordered(checks_module.run(con, prepared, job))
        for check in found:
            check.pop("rows", None)
            check.pop("where", None)
            check["hasRows"] = False
        return found
    finally:
        con.close()
