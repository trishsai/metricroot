"""Excel .xlsx reading.

openpyxl, not DuckDB's excel extension, after trying both (duckdb 2.0.1):

* title rows above the header: the extension returns **no rows** unless the
  range is given, which would be a silent loss;
* a formula saved without a value comes back as NULL, which cannot be told
  from an empty cell;
* with all_varchar, dates arrive as serial numbers and booleans as 1/0, and an
  error cell cannot be told from text;
* it is about five times faster. That is the price paid here for correctness.

So the app needs no DuckDB extension at all.
"""

from __future__ import annotations

import csv
import datetime as dt
import math
import re
import warnings
import zipfile
from pathlib import Path
from xml.etree import ElementTree

from .db import Job, sql_str
from .errors import ImportProblem
from .text import strip

HEADER_SEARCH = 50
UNCALCULATED = "#UNCALCULATED!"
_REF = re.compile(r"([A-Z]+)(\d+)$")
_FORMULA = re.compile(rb"<(?:\w+:)?f[ >/]")


class _Wider(Exception):
    def __init__(self, width: int) -> None:
        self.width = width


def column_letters(index: int) -> str:
    letters = ""
    index += 1
    while index:
        index, remainder = divmod(index - 1, 26)
        letters = chr(65 + remainder) + letters
    return letters


def _column_index(letters: str) -> int:
    index = 0
    for char in letters:
        index = index * 26 + ord(char) - 64
    return index - 1


def cell_text(value) -> tuple[str, bool]:
    """(text, was a number)."""
    if value is None:
        return "", False
    if isinstance(value, str):
        return value, False
    if isinstance(value, bool):
        return ("TRUE" if value else "FALSE"), False
    if isinstance(value, int):
        return str(value), True
    if isinstance(value, float):
        if math.isfinite(value) and value.is_integer() and abs(value) < 1e16:
            return str(int(value)), True
        return repr(value), True
    if isinstance(value, dt.datetime):
        if (value.hour, value.minute, value.second, value.microsecond) == (0, 0, 0, 0):
            return value.date().isoformat(), False
        return value.isoformat(sep=" "), False
    if isinstance(value, dt.timedelta):
        return str(value), False
    return value.isoformat() if hasattr(value, "isoformat") else str(value), False


def _uncalculated(path: Path, member: str, job: Job) -> dict[int, list[int]]:
    """Cells holding a formula with no saved value: {row number: [columns]}."""
    with zipfile.ZipFile(path) as archive:
        with archive.open(member) as handle:
            tail = b""
            found = False
            while chunk := handle.read(1024 * 1024):
                if _FORMULA.search(tail + chunk):
                    found = True
                    break
                tail = chunk[-16:]
        if not found:
            return {}
        cells: dict[int, list[int]] = {}
        row_number = column = 0
        with archive.open(member) as handle:
            for event, element in ElementTree.iterparse(handle, events=("start", "end")):
                tag = element.tag.rsplit("}", 1)[-1]
                if event == "start":
                    if tag == "row":
                        row_number = int(element.get("r") or row_number + 1)
                        column = 0
                        if not row_number % 5000:
                            job.check()
                    continue
                if tag == "c":
                    match = _REF.match(element.get("r") or "")
                    index = _column_index(match.group(1)) if match else column
                    column = index + 1
                    has_formula = has_value = False
                    for child in element:
                        name = child.tag.rsplit("}", 1)[-1]
                        if name == "f":
                            has_formula = True
                        elif name == "v":
                            # An empty <v/> on a text formula is a real empty string.
                            has_value = bool(child.text) or element.get("t") == "str"
                    if has_formula and not has_value:
                        cells.setdefault(row_number, []).append(index)
                elif tag == "row":
                    element.clear()
        return cells


def open_workbook(path: Path):
    import openpyxl

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            # Hand over the bytes, not the path: openpyxl refuses a real workbook
            # whose name ends in anything but .xlsx.
            return openpyxl.load_workbook(path.open("rb"), read_only=True, data_only=True, keep_links=False)
    except Exception as error:  # openpyxl raises many types for a damaged file
        raise ImportProblem("This workbook cannot be opened",
                            f"It appears to be damaged or incomplete ({type(error).__name__}).") from None


def sheet_names(book) -> tuple[list[str], str]:
    names = [sheet.title for sheet in book.worksheets]
    if not names:
        raise ImportProblem("This workbook has no worksheets", "It only holds charts or macros.")
    visible = [s.title for s in book.worksheets if getattr(s, "sheet_state", "visible") == "visible"]
    return names, (visible or names)[0]


def _rows(sheet, uncalculated: dict[int, list[int]]):
    """Yield (row number, texts, numeric flags)."""
    sheet.reset_dimensions()
    for number, values in enumerate(sheet.iter_rows(values_only=True), start=1):
        cells = [cell_text(v) for v in values]
        texts = [c[0] for c in cells]
        numeric = [c[1] for c in cells]
        for column in uncalculated.get(number, ()):
            while len(texts) <= column:
                texts.append("")
                numeric.append(False)
            texts[column] = UNCALCULATED
            numeric[column] = False
        yield number, texts, numeric


def _filled(texts: list[str]) -> int:
    return sum(1 for t in texts if strip(t))


def read_xlsx(snapshot: Path, sheet_name: str | None, work: Path, job: Job) -> dict:
    book = open_workbook(snapshot)
    try:
        names, default = sheet_names(book)
        chosen = sheet_name or default
        if chosen not in names:
            raise ImportProblem("That sheet is not in this workbook", f"There is no sheet called “{chosen}”.")
        sheet = book[chosen]
        member = getattr(sheet, "_worksheet_path", None)
        uncalculated = _uncalculated(snapshot, member, job) if member else {}

        head = []
        for number, texts, _ in _rows(sheet, uncalculated):
            if _filled(texts):
                head.append((number, texts))
            if len(head) >= HEADER_SEARCH:
                break
        if not head:
            raise ImportProblem("This sheet is empty", f"“{chosen}” has no values.")
        widest = max(_filled(t) for _, t in head)
        needed = max(1, math.ceil(widest * 0.6))
        header_number, header = next((n, t) for n, t in head if _filled(t) >= needed)

        width = max(len(t) for n, t in head if n >= header_number)
        while True:
            try:
                meta = _write(sheet, uncalculated, header_number, width, work, job)
                break
            except _Wider as wider:
                width = wider.width
        meta.update(sheets=names, sheet=chosen, headerRow=header_number)
        return meta
    except ImportProblem:
        raise
    except (zipfile.BadZipFile, ElementTree.ParseError, KeyError, ValueError, OSError) as error:
        raise ImportProblem("This workbook cannot be read",
                            f"It appears to be damaged ({type(error).__name__}).") from None
    finally:
        book.close()


def _write(sheet, uncalculated, header_number: int, width: int, work: Path, job: Job) -> dict:
    preamble, header = [], []
    rows = blank = 0
    used = [False] * width
    with open(work, "w", encoding="utf-8", newline="") as out:
        write = csv.writer(out, lineterminator="\n", quoting=csv.QUOTE_ALL).writerow
        for number, texts, numeric in _rows(sheet, uncalculated):
            if not number % 5000:
                job.check()
            if number < header_number:
                if _filled(texts):
                    preamble.append({"row": number, "text": " | ".join(t for t in texts if t)[:200]})
                continue
            if number == header_number:
                header = texts
                continue
            if not _filled(texts):
                blank += 1
                continue
            if len(texts) > width:
                if _filled(texts[width:]):
                    raise _Wider(len(texts))
                del texts[width:], numeric[width:]
            elif len(texts) < width:
                pad = width - len(texts)
                texts += [""] * pad
                numeric += [False] * pad
            for index, text in enumerate(texts):
                if text:
                    used[index] = True
            rows += 1
            flags = "".join(["1" if n else "0" for n in numeric])
            write([*texts, flags, number])
    header = (list(header) + [""] * width)[:width]
    # Trailing blank rows are formatting left behind, not data.
    return {
        "headers": header, "width": width, "rows": rows, "blankRows": blank, "used": used,
        "preamble": preamble[:20], "preambleCount": len(preamble),
        "uncalculated": sum(len(v) for k, v in uncalculated.items() if k > header_number),
    }


def load_sql(work: Path, width: int) -> str:
    columns = ", ".join([f"'c{i}': 'VARCHAR'" for i in range(width)] + ["'__flags': 'VARCHAR'", "'__row': 'BIGINT'"])
    select = ", ".join(["__row", "__flags"] + [f"nullif(c{i}, '') AS c{i}" for i in range(width)])
    return (f"CREATE TABLE raw AS SELECT {select} FROM read_csv({sql_str(work)}, columns={{{columns}}}, "
            f"header=false, delim=',', quote='\"', escape='\"', new_line='\\n', auto_detect=false, "
            f"strict_mode=true, max_line_size=33554432, parallel=false)")
