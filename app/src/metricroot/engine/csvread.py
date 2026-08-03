"""CSV and TSV reading where every record keeps its row number.

Python's csv module does the parsing so that record numbers, rejected lines and
the data itself all come from one pass. The result is written back out as a
normalised UTF-8 file that DuckDB loads with explicit settings.
"""

from __future__ import annotations

import codecs
import csv
import io
from collections import Counter, deque
from pathlib import Path

from .db import Job, sql_str
from .errors import ImportProblem
from .text import strip

DELIMITERS = [",", ";", "\t", "|"]
FIELD_LIMIT = 1024 * 1024  # also bounds how far a stray quote can run
MAX_REJECTS_KEPT = 10_000
RAW_TEXT_KEPT = 500
CHUNK = 1024 * 1024


def _decodes(path: Path, encoding: str) -> bool:
    decoder = codecs.getincrementaldecoder(encoding)()
    try:
        with open(path, "rb") as handle:
            while chunk := handle.read(CHUNK):
                decoder.decode(chunk)
            decoder.decode(b"", final=True)
    except UnicodeDecodeError:
        return False
    return True


def detect_encoding(path: Path) -> tuple[str, str, bool]:
    """Return (codec, label, used_fallback)."""
    with open(path, "rb") as handle:
        head = handle.read(8192)
    if head.startswith(codecs.BOM_UTF8):
        codec, label = "utf-8-sig", "UTF-8 with BOM"
    elif head.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        codec, label = "utf-16", "UTF-16"
    else:
        even, odd = head[0::2].count(0), head[1::2].count(0)
        half = max(1, len(head) // 2)
        if odd > half * 0.3 and even < half * 0.05:
            codec, label = "utf-16-le", "UTF-16"
        elif even > half * 0.3 and odd < half * 0.05:
            codec, label = "utf-16-be", "UTF-16"
        elif b"\x00" in head:
            raise ImportProblem("This file is not text",
                                "It contains binary data. Choose a CSV, Parquet or .xlsx file.")
        else:
            codec, label = "utf-8", "UTF-8"
    if _decodes(path, codec):
        return codec, label, False
    if codec.startswith("utf-16"):
        raise ImportProblem("This UTF-16 file is damaged", "Part of it cannot be decoded. Export it again.")
    if _decodes(path, "cp1252"):
        return "cp1252", "Windows-1252", True
    return "latin-1", "Latin-1", True


def detect_delimiter(path: Path, codec: str, name: str) -> str:
    if Path(name).suffix.lower() in (".tsv", ".tab"):
        return "\t"
    with open(path, encoding=codec, newline="", errors="replace") as handle:
        sample = handle.read(256 * 1024)
    truncated = len(sample) == 256 * 1024
    best, best_score = ",", None
    for delimiter in DELIMITERS:
        counts = []
        reader = csv.reader(io.StringIO(sample, newline=""), delimiter=delimiter)
        try:
            for row in reader:
                if row:
                    counts.append(len(row))
                if len(counts) >= 200:
                    break
        except csv.Error:
            pass
        else:
            if truncated and len(counts) > 1 and len(counts) < 200:
                counts.pop()
        if not counts:
            continue
        modal = Counter(counts).most_common(1)[0][0]
        if modal < 2:
            continue
        score = (counts[0] == modal, counts.count(modal) / len(counts), modal)
        if best_score is None or score > best_score:
            best, best_score = delimiter, score
    return best


class _Lines:
    """Physical lines, remembering which ones the current record consumed."""

    def __init__(self, handle) -> None:
        self.handle = handle
        self.back: deque[str] = deque()
        self.taken: list[str] = []

    def __iter__(self):
        return self

    def __next__(self) -> str:
        line = self.back.popleft() if self.back else next(self.handle)
        self.taken.append(line)
        return line


def _records(path: Path, codec: str, delimiter: str):
    """Yield (record number, fields or None, raw text, line number, problem, spans lines)."""
    number = 0
    line_number = 1
    with open(path, encoding=codec, newline="") as handle:
        lines = _Lines(handle)
        reader = csv.reader(lines, delimiter=delimiter, strict=True)
        while True:
            lines.taken.clear()
            try:
                row = next(reader)
            except StopIteration:
                return
            except csv.Error as error:
                taken = lines.taken
                if not taken:
                    return
                # Reject only the first physical line; read the rest again.
                lines.back.extendleft(reversed(taken[1:]))
                number += 1
                reason = str(error)
                if "unexpected end of data" in reason or "field larger" in reason:
                    reason = "a quote mark is opened and never closed"
                elif "expected after" in reason:
                    reason = "text follows a closing quote mark"
                yield number, None, taken[0].rstrip("\r\n"), line_number, reason, False
                line_number += 1
                continue
            number += 1
            used = len(lines.taken)
            yield number, row, lines.taken, line_number, None, used > 1
            line_number += used


def read_csv(snapshot: Path, name: str, work: Path, job: Job, delimiter: str | None = None) -> dict:
    """Parse the file into ``work`` (normalised CSV) and describe what was found."""
    csv.field_size_limit(FIELD_LIMIT)
    codec, label, fallback = detect_encoding(snapshot)
    delimiter = delimiter or detect_delimiter(snapshot, codec, name)

    preview = []
    for record in _records(snapshot, codec, delimiter):
        if record[1] is not None and any(strip(v) for v in record[1]):
            preview.append((record[0], len(record[1]), record[1]))
        if len(preview) >= 100:
            break
    if not preview:
        raise ImportProblem("This file is empty", "It has no column names and no rows.")

    # Title lines above the header: fewer fields than the table that follows.
    widths = Counter(p[1] for p in preview)
    modal = widths.most_common(1)[0][0]
    header_at = 0
    if modal > 1:
        for index, (_, width, _) in enumerate(preview[:21]):
            if width >= modal:
                header_at = index
                break
    header_number, _, header = preview[header_at]
    # Trailing empty header cells are usually stray delimiters.
    width = len(header)
    preamble, rejects = [], []
    rejected = blank = trimmed = multiline = rows = 0
    multiline_rows: list[int] = []

    out = open(work, "w", encoding="utf-8", newline="")
    try:
        writer = csv.writer(out, lineterminator="\n", quoting=csv.QUOTE_ALL)
        write = writer.writerow
        for number, row, raw, line, problem, spans in _records(snapshot, codec, delimiter):
            if not number % 20000:
                job.check()
            if number < header_number:
                preamble.append({"row": number, "text": (delimiter.join(row) if row else str(raw))[:200]})
                continue
            if number == header_number:
                continue
            if row is None:
                rejected += 1
                if len(rejects) < MAX_REJECTS_KEPT:
                    rejects.append((number, line, problem, raw[:RAW_TEXT_KEPT]))
                continue
            if len(row) != width:
                if not any(strip(v) for v in row):
                    blank += 1
                    continue
                if len(row) > width and not any(strip(v) for v in row[width:]):
                    del row[width:]
                    trimmed += 1
                else:
                    rejected += 1
                    if len(rejects) < MAX_REJECTS_KEPT:
                        text = "".join(raw).rstrip("\r\n")[:RAW_TEXT_KEPT]
                        rejects.append((number, line, f"has {len(row)} values where {width} were expected", text))
                    continue
            elif not row[0] and not any(strip(v) for v in row):
                blank += 1
                continue
            if spans:
                multiline += 1
                if len(multiline_rows) < MAX_REJECTS_KEPT:
                    multiline_rows.append(number)
            rows += 1
            row.append(number)
            write(row)
        # Single-column files: a blank line is a blank row, not a record.
    except UnicodeError:
        raise ImportProblem("This file could not be decoded", "Save it as UTF-8 CSV and choose it again.") from None
    finally:
        out.close()

    return {
        "headers": header, "encoding": label, "encodingFallback": fallback, "delimiter": delimiter,
        "headerRow": header_number, "rows": rows, "rejected": rejected, "rejects": rejects, "blankRows": blank,
        "trimmedRows": trimmed, "multilineRows": multiline, "multilineRowNumbers": multiline_rows,
        "preamble": preamble[:20], "preambleCount": len(preamble), "width": width,
    }


def load_sql(work: Path, width: int, parallel: bool) -> str:
    columns = ", ".join([f"'c{i}': 'VARCHAR'" for i in range(width)] + ["'__row': 'BIGINT'"])
    select = ", ".join(["__row"] + [f"nullif(c{i}, '') AS c{i}" for i in range(width)])
    return (f"CREATE TABLE raw AS SELECT {select} FROM read_csv({sql_str(work)}, columns={{{columns}}}, "
            f"header=false, delim=',', quote='\"', escape='\"', new_line='\\n', auto_detect=false, "
            f"strict_mode=true, null_padding=false, max_line_size=33554432, "
            f"parallel={'true' if parallel else 'false'})")
