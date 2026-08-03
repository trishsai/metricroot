# How it works

Metricroot is an evidence tool. It says which rows account for a change in a total. It never claims a business cause. Its wording is "account for" and "records behind".

The app is local. It has no account and no telemetry, and it makes no network requests. The **Help** menu opens the user guide and the licences from files inside the app, in your browser. DuckDB is opened with extension installing and loading turned off.

## Components

| Part | Path under `app/src/metricroot/` | Role |
|---|---|---|
| Engine | `engine/` | Python and DuckDB. Reading, comparing, checks, verdict, exports, storage, command line. No Qt |
| Bridge | `bridge/` | Qt objects and worker threads. QML sees one object, `app` |
| Interface | `qml/` | Qt Quick screens |
| Assets | `assets/` | Fonts, icons, report style sheet |
| Sample | `sample/` | Made-up data, its generator and expected answers |

The names the QML relies on in `app`, `app.setup`, `app.result` and `app.result.evidence` are listed in `app/tests/test_bridge.py`. Numbers cross the bridge twice: as a floating point number for drawing, and as exact formatted text for reading.

## Data flow

1. **Import.** The file is copied byte for byte and the copy is named by its SHA-256. The copy is made read-only. The file type is judged from its content first and its name second.
2. **Read.** Each file is loaded into its own DuckDB database. Values are kept as text so Metricroot decides what parses. Each row keeps its place in the source file.
3. **Profile.** Each column gets a type, blank count, distinct count and samples.
4. **Suggest.** Columns are paired by name, then by likeness of name and values. A key, measure and categories are suggested only where the evidence is good.
5. **Preflight.** The data checks run in the background as choices change.
6. **Compare.** Each side is prepared on its own: key, measure, categories and whether each row meets the filters. Then records are classified, totals added, categories broken down, checks run and the verdict decided.
7. **Save.** The result goes to `analysis.duckdb` and `manifest.json`.
8. **Show and export.** The app, the report, the CSV files and the command line read the same analysis through `engine/explore.py`, so they show the same records and words.

## Storage and manifest

```text
settings.json
staging/                                  files being set up, cleared on exit
comparisons/<id>/comparison.json          name, saved configuration, list of runs
comparisons/<id>/snapshots/<sha256>.<ext> read-only copies of the files
comparisons/<id>/runs/<run id>/manifest.json
comparisons/<id>/runs/<run id>/analysis.duckdb
```

The environment variable `METRICROOT_HOME` moves this folder. JSON files are written to a temporary file and then renamed. `analysis.duckdb` can be rebuilt from the manifest and the stored copies, and the app does so if it is missing.

A manifest holds:

- ids, name, time, app, engine and DuckDB versions
- for each file: name without folders, fingerprint, size, format, encoding, delimiter, sheet, header row, row count, import time and columns
- configuration: column pairs, key, measure, categories, filters, number style and tolerance
- results: totals, row counts, kinds of change, category checks, data checks, verdict, number styles read and decimal places

The command line `rerun` checks the fingerprints, runs the comparison again from the manifest, and compares totals, row counts, kinds of change, checks, verdict, category results, number styles and decimal places. See the [example](example/README.md).

Command line exit status: 0 for **Totals reconcile** or **Read with care**, 1 for **Do not rely on this** or a rerun that differs, 2 if the comparison could not run.

## Reading rules

**Row numbers.** CSV and .xlsx use spreadsheet row numbers, with the header normally in row 1. Parquet uses the record number from 1. A CSV record that spans several lines has one number.

**Encodings.** UTF-8, UTF-8 with BOM and UTF-16, with Windows-1252 or Latin-1 as a fallback that raises a check.

**Rejected lines** are counted, kept for viewing, and left out of both totals. A field over 1 MiB rejects its line.

**Empty data.** A file with column names and no rows is refused. It is not read as "everything removed".

### Why CSV uses Python's csv module

Python's `csv` module, in strict mode, gives record numbers, rejected lines and the data in one pass. The accepted rows are written to a clean file that DuckDB then loads with fixed settings.

### Why .xlsx uses openpyxl

DuckDB's excel extension was tried with DuckDB 2.0.1 and set aside:

- with title rows above the header it returned no rows
- a formula saved without a value looked the same as an empty cell
- dates arrived as serial numbers, and an error cell could not be told from text

openpyxl is about five times slower. That is the price paid for correct reading. No DuckDB extension is needed.

## Numbers and keys

**Exact decimals.** The measure becomes `DECIMAL(38,10)` and is added as a decimal, so totals do not drift as floating point sums do. More than 10 decimal places are rounded half away from zero, with a note. Values of 10^21 or more are unreadable, as are NaN and infinity. A blank adds 0.

**Null words.** For numbers and dates: blank, `null`, `n/a`, `na`, `-`, `--`, dashes, `nan`, `none`, `nil`, `\N`. For keys the list is shorter (blank, `null`, `\N`, `n/a` and spreadsheet errors), so a real key such as `NA` or `-` survives.

**Number style.** With automatic detection, evidence in the column decides, then evidence in the other file. Failing that, `1,234` means thousands. `1.234` means a decimal point unless the delimiter is a semicolon.

**Keys** are trimmed text. A key of several columns is length-prefixed internally, so ("a", "bc") and ("ab", "c") stay different. Numbers that come from .xlsx or Parquet as `1001.0` match `1001`. In a CSV, `1001.0` is different text from `1001`.

## Classification

Every row, or pair of rows with the same key, gets exactly one class. The first rule that applies wins:

1. Outside the filters on every side it has: excluded.
2. Key repeated in either file, or blank: uncertain, row by row.
3. Measure unreadable on a side that meets the filters: uncertain.
4. Only in the later file: new. Only in the earlier file: removed.
5. Meets the filters on one side only: left filter or entered filter.
6. A category differs: moved.
7. The measure differs: changed.
8. Otherwise: unchanged.

A record's effect is its later value if it meets the filters, minus its earlier value if it meets them. A move from blank to 0 has no effect and is noted, not counted as a change.

## The reconciliation identity

```text
later total = earlier total
            + new + removed + changed + moved
            + entered filter + left filter + uncertain
            + unexplained
```

The two totals are added up **from each file's own rows**, not from the matched table. If matching dropped or doubled a row, a total built from the matched table would agree with itself and hide the fault. Because the totals are separate, the check can fail. A second check confirms that every source row is in exactly one record. **Unexplained** is always reported and never folded into another line. The default tolerance is 0.000001.

## Categories

For each category column and value:

```text
later sum - earlier sum = new + removed + changed + moved in + moved out
                        + entered filter + left filter + uncertain
```

The sums on the left come from each file on its own. A record moved because of another column counts as changed in this one if its measure differs. Over all values, the changes add to the total change. Both rules are checked.

**Identity of a value.** Values are compared exactly, so `North` and `north` are two values and raise a check. A value is blank only if it is empty or spaces. Blank is shown as "(blank)", and the literal text "(blank)" is shown as “(blank)” (text). The 40 values with the largest change are listed and the rest are combined.

## Verdict rules

The rules are in one place, `engine/verdict.py`, and printed in every report.

| Verdict | Rule |
|---|---|
| Do not rely on this | Any critical check, or unexplained above the tolerance |
| Read with care | Otherwise, any caution check, or any uncertain record |
| Totals reconcile | Otherwise |

Information checks, new records and removed records do not lower the verdict.

Severity depends on size for some checks. Rejected lines are critical above 5% of lines. Unreadable values are critical above 20% of rows. Repeated or blank keys are critical above half the rows. Fewer than 5% of keys in common is critical, fewer than 20% a caution. A constant factor that is a power of ten is critical, and another constant factor a caution.

## Threading

Slow work runs off the interface thread: a pool of four workers, plus one serial thread for work that shares a database connection. Starting a new job of the same kind cancels the old one and drops its result. Cancel interrupts DuckDB. Each export opens its own connection.

The evidence table loads 200 rows at a time and keeps a limited number of blocks, so large results are not held in memory whole. Each database is limited to a quarter of the machine's memory, between 1 and 4 GiB, and can spill to disk.

## Testing

From `app/`, run `python -m pytest`.

| File | Covers |
|---|---|
| `test_sample.py` | The sample against answers computed with plain Python, without the engine |
| `test_property.py` | Random small datasets against a simple decimal implementation |
| `test_numbers.py` | Number parsing |
| `test_filters.py` | Every filter condition |
| `test_formats.py` | The same data as CSV, Parquet and .xlsx gives the same answers |
| `test_hostile.py` | Broken and awkward files |
| `test_overlap.py` | Files that share few keys |
| `test_bridge.py` | The Qt objects, driven as the interface drives them |

`tests/perf.py` is a timing script, not a test. See [measured sizes](performance.md).

## Rules for working on the code

- The engine imports no Qt.
- No machine paths, user names, email addresses or secrets in source files.
- On an ExFAT drive, keep virtual environments and builds on the internal disk, set `PYTHONPYCACHEPREFIX` outside the drive, and ignore the `._` files.
