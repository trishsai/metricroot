"""Importing one file: immutable copy, raw table, column profile."""

from __future__ import annotations

import contextlib
import datetime as dt
import hashlib
import json
import os
import re
import stat
import uuid
from dataclasses import dataclass
from pathlib import Path

from . import csvread, parquetread, sniff, xlsxread
from .dates import ANY as ANY_DATE
from .db import Job, connect
from .errors import Cancelled, EngineError, ImportProblem
from .numbers import pattern
from .text import NULL_TOKENS, in_list, plural, strip, trim_sql

FORMAT_LABEL = {"csv": "CSV", "tsv": "TSV", "xlsx": "Excel", "parquet": "Parquet"}
SAMPLE_ROWS = 200_000
EXACT_DISTINCT = 500_000
PREVIEW_ROWS = 8

_INTEGER_EN = r"[(]?[+\-−]?\s*\D{0,3}?\s*(?:\d{1,3}(?:,\d{3})+|\d+)\s*\D{0,3}?[)]?"
_KEY_NAME = re.compile(r"(^|[^a-z])(id|key|no|num|number|code|sku|ref|reference|uuid|guid)([^a-z]|$)|id$")


@dataclass
class Dataset:
    meta: dict
    db_path: Path
    snapshot: Path

    @property
    def columns(self) -> list[dict]:
        return self.meta["columns"]

    @property
    def names(self) -> list[str]:
        return [c["name"] for c in self.meta["columns"]]

    def column(self, name: str) -> dict | None:
        return next((c for c in self.meta["columns"] if c["name"] == name), None)


def native_expr(column: dict) -> str:
    if column["native"] == "all":
        return "true"
    if column["native"] == "mixed":
        return f"substr(__flags, {column['source'] + 1}, 1) = '1'"
    return "false"


def size_text(size: int) -> str:
    value = float(size)
    for unit in ("bytes", "KB", "MB", "GB"):
        if value < 1000 or unit == "GB":
            return f"{int(value)} {unit}" if unit == "bytes" else f"{value:.1f} {unit}"
        value /= 1000
    return str(size)


def snapshot_file(source: Path, folder: Path, job: Job) -> tuple[Path, str, int]:
    """Copy ``source`` byte for byte to <folder>/<sha256>.<ext>, read-only."""
    folder.mkdir(parents=True, exist_ok=True)
    partial = folder / f".{uuid.uuid4().hex}.part"
    digest = hashlib.sha256()
    size = 0
    try:
        with open(source, "rb") as src, open(partial, "wb") as out:
            while chunk := src.read(4 * 1024 * 1024):
                job.check()
                digest.update(chunk)
                out.write(chunk)
                size += len(chunk)
        sha = digest.hexdigest()
        suffix = source.suffix.lower()
        if not re.fullmatch(r"\.[a-z0-9]{1,8}", suffix):
            suffix = ".dat"
        target = folder / f"{sha}{suffix}"
        if not target.exists():
            os.replace(partial, target)
            os.chmod(target, stat.S_IREAD | stat.S_IRGRP)
        return target, sha, size
    finally:
        with contextlib.suppress(OSError):
            partial.unlink()


def _unique_names(headers: list[str]) -> tuple[list[str], list[str]]:
    seen: set[str] = set()
    names, renamed = [], []
    for index, raw in enumerate(headers):
        name = strip(str(raw)) or f"Column {xlsxread.column_letters(index)}"
        if name in seen:
            number = 2
            while f"{name} ({number})" in seen:
                number += 1
            renamed.append(name)
            name = f"{name} ({number})"
        seen.add(name)
        names.append(name)
    return names, renamed


def import_file(source: str | Path, workdir: Path, *, sheet: str | None = None, job: Job | None = None,
                name: str | None = None, delimiter: str | None = None) -> Dataset:
    """Read ``source`` into ``workdir``. Raises ImportProblem with a plain message."""
    job = job or Job()
    source = Path(source)
    file_name = name or source.name
    try:
        if source.is_dir():
            if source.suffix.lower() == ".numbers":
                raise ImportProblem("This is a Numbers document",
                                    "In Numbers choose File, Export To, then CSV or Excel.")
            raise ImportProblem("That is a folder", "Choose a CSV, Parquet or .xlsx file.")
        if not source.is_file():
            raise ImportProblem("This file can’t be found", "It may have been moved or renamed.")
        snapshot, sha, size = snapshot_file(source, workdir / "snapshots", job)
    except PermissionError:
        raise ImportProblem("Metricroot can’t open this file",
                            "You may not have permission, or another program has it locked. "
                            "Close it there and try again.") from None
    except OSError as error:
        raise ImportProblem("This file can’t be read", error.strerror or type(error).__name__) from None

    try:
        return _load(snapshot, sha, size, file_name, workdir, sheet, delimiter, job)
    except (EngineError, Cancelled):
        raise
    except MemoryError:
        raise ImportProblem("This file is too large for the memory available",
                            "Close other programs, or save the data as CSV or Parquet.") from None


def _load(snapshot: Path, sha: str, size: int, file_name: str, workdir: Path, sheet: str | None,
          delimiter: str | None, job: Job) -> Dataset:
    import duckdb

    kind = sniff.detect(snapshot, file_name)
    data = workdir / "data"
    data.mkdir(parents=True, exist_ok=True)
    token = uuid.uuid4().hex
    db_path = data / f"{token}.duckdb"
    normalised = data / f"{token}.csv"
    con = connect(db_path, temp_dir=data / "tmp")
    keep = False
    try:
        with job.watch(con):
            job.say(f"Reading {file_name}")
            meta: dict = {"fileName": file_name, "sha256": sha, "size": size, "format": FORMAT_LABEL[kind],
                          "snapshot": snapshot.name, "encoding": "", "delimiter": "", "sheet": "", "sheets": [],
                          "headerRow": 1}
            rejects: list = []
            kinds: list[str] | None = None
            used: list[bool] | None = None
            if kind in ("csv", "tsv"):
                found = csvread.read_csv(snapshot, file_name, normalised, job,
                                         delimiter or ("\t" if kind == "tsv" else None))
                job.say(f"Loading {file_name}")
                con.execute(csvread.load_sql(normalised, found["width"], parallel=not found["multilineRows"]))
                rejects = found.pop("rejects")
                native = "none"
                for key in ("encoding", "delimiter", "headerRow"):
                    meta[key] = found[key]
            elif kind == "xlsx":
                found = xlsxread.read_xlsx(snapshot, sheet, normalised, job)
                job.say(f"Loading {file_name}")
                con.execute(xlsxread.load_sql(normalised, found["width"]))
                used = found["used"]
                native = "mixed"
                for key in ("sheet", "sheets", "headerRow"):
                    meta[key] = found[key]
            else:
                found = parquetread.read_parquet(con, str(snapshot))
                kinds = found["kinds"]
                native = "none"
                meta["headerRow"] = 0

            rows = found["rows"]
            if rows == 0:
                if found.get("rejected"):
                    raise ImportProblem("No row could be read",
                                        f"All {found['rejected']:,} data lines have the wrong number of values or "
                                        "broken quotes. Check the file’s delimiter and export it again.")
                raise ImportProblem("This file has column names but no rows",
                                    "There is nothing to compare. Check that the export finished.")

            headers = list(found["headers"])
            keep_columns = []
            for index, header in enumerate(headers):
                if not strip(str(header)):
                    empty = (not used[index]) if used is not None else (
                        con.execute(f"SELECT count(c{index}) FROM raw").fetchone()[0] == 0)
                    if empty:
                        continue
                keep_columns.append(index)
            if not keep_columns:
                raise ImportProblem("This file has no columns", "No column names or values were found.")
            all_names, renamed = _unique_names(headers)

            con.execute("CREATE TABLE rejects(__row BIGINT, line BIGINT, reason VARCHAR, raw VARCHAR)")
            if rejects:
                con.executemany("INSERT INTO rejects VALUES (?, ?, ?, ?)", rejects)

            columns = []
            for index in keep_columns:
                column_native = native
                kind_hint = None
                if kinds is not None:
                    kind_hint = kinds[index]
                    column_native = "all" if kind_hint in ("integer", "decimal") else "none"
                columns.append({"name": all_names[index], "source": index, "sql": f"c{index}",
                                "native": column_native, "parquetKind": kind_hint})

            job.say(f"Looking at the columns of {file_name}")
            for column in columns:
                job.check()
                column.update(_profile(con, column, rows))

            meta.update(
                columns=columns, rowCount=rows, columnCount=len(columns), importedAt=dt.datetime.now(dt.UTC)
                .replace(microsecond=0).isoformat().replace("+00:00", "Z"),
                sizeText=size_text(size), rowText=plural(rows, "row"),
                previewRows=_preview(con, columns),
                notes={
                    "encodingFallback": bool(found.get("encodingFallback")),
                    "rejected": found.get("rejected", 0), "blankRows": found.get("blankRows", 0),
                    "trimmedRows": found.get("trimmedRows", 0), "multilineRows": found.get("multilineRows", 0),
                    "multilineRowNumbers": found.get("multilineRowNumbers", []),
                    "preamble": found.get("preamble", []), "preambleCount": found.get("preambleCount", 0),
                    "uncalculated": found.get("uncalculated", 0), "renamedColumns": renamed,
                })
            con.execute("CREATE TABLE meta(json VARCHAR)")
            con.execute("INSERT INTO meta VALUES (?)", [json.dumps(meta)])
        keep = True
        return Dataset(meta, db_path, snapshot)
    except duckdb.Error as error:
        if job.cancelled:
            raise Cancelled() from None
        raise ImportProblem("This file could not be loaded", str(error).splitlines()[0][:300]) from None
    finally:
        con.close()
        with contextlib.suppress(OSError):
            normalised.unlink()
        if not keep:
            with contextlib.suppress(OSError):
                db_path.unlink()


def _profile(con, column: dict, rows: int) -> dict:
    name = column["sql"]
    step = max(1, rows // SAMPLE_ROWS)
    sample = f"WHERE __row % {step} = 0" if step > 1 else ""
    native = native_expr(column)
    nulls_sql = in_list("coalesce(lower(t), '')", NULL_TOKENS)
    blank, null_tokens = con.execute(f"""
        SELECT count(*) FILTER (t = ''), count(*) FILTER ({nulls_sql})
        FROM (SELECT coalesce({trim_sql(name)}, '') AS t FROM raw)""").fetchone()
    pat_en, pat_eu = pattern("en").replace("'", "''"), pattern("eu").replace("'", "''")
    total, leading, numeric, integer, dates, booleans = con.execute(f"""
        SELECT count(*),
               count(*) FILTER (NOT nat AND regexp_full_match(t, '[+\\-]?0\\d+(?:[.,]\\d+)?')),
               count(*) FILTER (nat OR regexp_full_match(t, '{pat_en}') OR regexp_full_match(t, '{pat_eu}')),
               count(*) FILTER (CASE WHEN nat THEN NOT contains(t, '.') AND NOT contains(t, 'e')
                                     ELSE regexp_full_match(t, '{_INTEGER_EN}') END),
               count(*) FILTER (regexp_full_match(t, '{ANY_DATE}')),
               count(*) FILTER (lower(t) IN ('true', 'false', 'yes', 'no'))
        FROM (SELECT {trim_sql(name)} AS t, ({native}) AS nat FROM raw {sample})
        WHERE NOT {nulls_sql}""").fetchone()

    hint = column.get("parquetKind")
    if hint and hint != "text":
        kind = hint if total else "empty"
    elif not total:
        kind = "empty"
    elif booleans == total:
        kind = "boolean"
    elif leading:
        kind = "text"
    elif numeric >= 0.9 * total:
        kind = "integer" if integer >= numeric else "decimal"
    elif dates >= 0.9 * total:
        kind = "date"
    else:
        kind = "text"

    values = f"(SELECT nullif({trim_sql(name)}, '') AS t FROM raw)"
    approx = rows > EXACT_DISTINCT
    if approx:
        distinct = con.execute(f"SELECT approx_count_distinct(t) FROM {values}").fetchone()[0]
        if distinct >= 0.9 * (rows - blank):
            approx = False
    if not approx:
        distinct = con.execute(f"SELECT count(DISTINCT t) FROM {values}").fetchone()[0]

    samples = [r[0][:40] for r in con.execute(f"""
        SELECT t FROM (SELECT t, min(__row) AS first FROM
               (SELECT __row, {trim_sql(name)} AS t FROM raw ORDER BY __row LIMIT 2000)
               WHERE t <> '' GROUP BY t) ORDER BY first LIMIT 3""").fetchall()]

    null_count = null_tokens if kind in ("integer", "decimal", "date") else blank
    share = null_count / rows if rows else 0.0
    score = (min(distinct, rows) / rows) * (1 - share) if rows else 0.0
    score *= {"text": 1.0, "integer": 0.95, "date": 0.5, "decimal": 0.2, "boolean": 0.05, "empty": 0.0}[kind]
    if _KEY_NAME.search(column["name"].lower()):
        score = min(1.0, score * 1.25)
    label = {"text": "Text", "integer": "Whole number", "decimal": "Decimal number", "date": "Date",
             "boolean": "True or false", "empty": "Empty"}[kind]
    return {
        "type": kind, "typeLabel": label, "nullCount": null_count,
        "numericShare": round(numeric / total, 4) if total and hint != "boolean" else 0.0,
        "leadingZeros": bool(leading),
        "nullText": f"{null_count:,} blank" if null_count else "",
        "distinctCount": distinct, "distinctApprox": approx,
        "isUnique": not approx and distinct == rows and blank == 0, "keyScore": round(score, 3), "samples": samples,
    }


def _preview(con, columns: list[dict]) -> list[list[str]]:
    select = ", ".join(c["sql"] for c in columns)
    found = con.execute(f"SELECT {select} FROM raw ORDER BY __row LIMIT {PREVIEW_ROWS}").fetchall()
    return [["" if v is None else v[:200] for v in row] for row in found]
