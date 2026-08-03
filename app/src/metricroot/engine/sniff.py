"""What a file really is, judged by its content first and its name second."""

from __future__ import annotations

import zipfile
from pathlib import Path

from .errors import ImportProblem

SAVE_AS = "Open it in Excel or Numbers and save it as .xlsx or CSV, then choose that file."


def _problem(title: str, detail: str) -> ImportProblem:
    return ImportProblem(title, detail)


def detect(path: Path, original_name: str) -> str:
    """Return "csv", "tsv", "xlsx" or "parquet", or explain why not."""
    ext = Path(original_name).suffix.lower()
    if original_name.startswith("~$"):
        raise _problem("This is Excel’s temporary lock file",
                       "Choose the workbook itself: the file with the same name without the leading ~$.")
    size = path.stat().st_size
    if size == 0:
        raise _problem("This file is empty", "It contains no bytes. Export it again and choose the new file.")
    with open(path, "rb") as handle:
        head = handle.read(65536)

    if head.startswith(b"PK\x03\x04") or head.startswith(b"PK\x05\x06"):
        return _zip_kind(path, ext)
    if head.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        with open(path, "rb") as handle:
            body = handle.read(8 * 1024 * 1024)
            handle.seek(max(0, size - 1024 * 1024))
            body += handle.read()
        if "EncryptedPackage".encode("utf-16-le") in body:
            raise _problem("This workbook is password protected",
                           "Metricroot does not open encrypted files. Remove the password in Excel "
                           "(File, Info, Protect Workbook), save a copy and choose that.")
        raise _problem("This is an old-style Excel file (.xls)", SAVE_AS)
    if head.startswith(b"PAR1"):
        return "parquet"

    lowered = head[:4096].lstrip(b"\xef\xbb\xbf\xff\xfe\x00 \t\r\n").lower()
    if lowered.startswith((b"<!doctype html", b"<html", b"<table", b"<?xml", b"<meta", b"<head", b"<body")):
        raise _problem("This file is a web page or XML, not a data table",
                       "Some systems save HTML with an .xls name. " + SAVE_AS)
    if head.startswith(b"%PDF"):
        raise _problem("This is a PDF", "Metricroot compares data files. Export the data as CSV, Parquet or .xlsx.")
    if head.startswith(b"SQLite format 3\x00"):
        raise _problem("This is a SQLite database", "Export the table you want to compare as CSV or Parquet.")
    if head.startswith(b"\x1f\x8b"):
        raise _problem("This file is compressed", "Unzip it first, then choose the file inside.")
    if ext == ".json" or lowered.startswith((b"[{", b'{"')):
        raise _problem("This is a JSON file", "Export the data as CSV, Parquet or .xlsx instead.")
    if ext in (".xls", ".xlsb", ".numbers", ".ods"):
        raise _problem(f"Metricroot can’t read {ext} files", SAVE_AS)
    if ext == ".parquet":
        raise _problem("This file is not a valid Parquet file",
                       "It is named .parquet but does not contain Parquet data. It may be incomplete.")
    if ext == ".xlsx":
        raise _problem("This is not really an Excel workbook",
                       "It is named .xlsx but contains something else. If it is text, rename it to .csv; "
                       "otherwise export it again.")
    if head.startswith((b"\x00\x00\xfe\xff", b"\xff\xfe\x00\x00")):
        raise _problem("UTF-32 text is not supported", "Save the file as UTF-8 CSV.")
    return "tsv" if ext in (".tsv", ".tab") else "csv"


def _zip_kind(path: Path, ext: str) -> str:
    try:
        with zipfile.ZipFile(path) as archive:
            names = set(archive.namelist())
            mimetype = archive.read("mimetype")[:200] if "mimetype" in names else b""
    except (zipfile.BadZipFile, OSError, KeyError):
        raise _problem("This file is damaged",
                       "It looks like a workbook but cannot be opened. It may be an incomplete download.") from None
    if "xl/workbook.xml" in names:
        return "xlsx"
    if "xl/workbook.bin" in names:
        raise _problem("Metricroot can’t read .xlsb files", SAVE_AS)
    if any(n.startswith("Index/") and n.endswith(".iwa") for n in names) or "Index.zip" in names:
        raise _problem("This is a Numbers document", "In Numbers choose File, Export To, then CSV or Excel.")
    if b"opendocument" in mimetype:
        raise _problem("Metricroot can’t read .ods files", SAVE_AS)
    if "word/document.xml" in names:
        raise _problem("This is a Word document", "Choose a CSV, Parquet or .xlsx file.")
    raise _problem("This is a zip archive, not a data file", "Unzip it first, then choose the file inside.")
