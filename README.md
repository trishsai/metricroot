<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="brand/mark-on-dark.svg">
  <img src="brand/mark.svg" alt="" width="72" height="72">
</picture>

# Metricroot

**This number changed between two versions of my data. Which records account for the change?**

A local, offline desktop app that compares two versions of a CSV, Parquet or Excel file and shows the exact records behind a changed total. It checks the data first, shows the arithmetic, and never guesses a business cause.

[![Release: Alpha 1](https://img.shields.io/badge/release-Alpha%201-1c917d)](https://github.com/trishsai/metricroot/releases/tag/v0.1.0)
[![Licence: MIT](https://img.shields.io/badge/licence-MIT-14303e)](LICENSE)
[![Platform: macOS, Apple silicon](https://img.shields.io/badge/platform-macOS%20%C2%B7%20Apple%20silicon-14303e)](docs/packaging.md)
[![CI](https://github.com/trishsai/metricroot/actions/workflows/build.yml/badge.svg?branch=main)](https://github.com/trishsai/metricroot/actions/workflows/build.yml)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-14303e)](app/pyproject.toml)

[Download](https://github.com/trishsai/metricroot/releases/tag/v0.1.0) ·
[Website](https://metricroot.vercel.app) ·
[User guide](docs/user-guide.md) ·
[How it works](docs/architecture.md) ·
[Example report](docs/example/README.md)

</div>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/app-dark.png">
  <img src="docs/images/app.png" alt="Metricroot showing a change of +346.30 split into new, removed, changed, moved and uncertain records, with the supporting rows underneath">
</picture>

<sub>The bundled sample, running in the real app. Fernhill Supply is made up.</sub>

## The problem

A weekly total moves by 0.8%. That tells you nothing. Underneath, 17 orders arrived, 10 disappeared, 7 changed value, 4 moved to another region and one order number appears twice. Most of it nearly cancels out. A spreadsheet will not show you that, and a dashboard shows only the total.

Metricroot takes the earlier file and the later file and lists the records that account for the difference. Choose any line or bar and the table underneath shows only the rows behind it, with the earlier and later values side by side and the row number each came from.

It is an **evidence tool**. It says which records account for a change. It does not say why anything changed.

## Status: Alpha 1

Metricroot 0.1.0 is an early but usable release for Apple silicon Macs. The engine is well tested. The app has been run end to end on real files. It has had very little use by other people yet.

| | State |
|---|---|
| **Works now** | CSV, TSV, Parquet and .xlsx files. Sum or count of records, filters, category breakdown, data checks and a verdict, evidence rows with record details, HTML report and CSV export, saved setups, rerun on new files, light and dark mode, reduced motion, keyboard use |
| **Tested** | 349 automated tests, run on macOS and on Windows by GitHub Actions. Real public files up to 50 MB (Parquet), 12.8 MB (CSV) and 7.6 MB (.xlsx). Generated pairs of up to 5 million rows. See [measured sizes](docs/performance.md) |
| **Not done** | **Windows**: the tests pass there, but the build scripts have never run and the app window has never been opened on Windows. **Notarisation**: the Mac app is signed ad hoc, so macOS asks you to allow it on first launch. **Intel Macs**. Averages and ratios. Live database connections. Tracing spreadsheet formulas. Old `.xls` files. PDF export (print the HTML report instead) |
| **Next** | Test and publish a Windows build. Sign and notarise the Mac app. Averages that are correct for groups of records. A `.xlsx` reader that is faster on big workbooks |

## Features

- **Two snapshots, any column names.** Matches columns that are named differently in each file and shows how sure it is.
- **Choose the key, measure and categories.** One or several key columns. The measure is a sum of a column or a count of records. Filters for text, numbers and dates.
- **Checks before the explanation.** Repeated or blank keys, files that share few keys, numbers read two ways, a change of unit, unreadable lines, spreadsheet errors, missing or retyped columns. Each check shows its rows.
- **A verdict you can trust.** *Totals reconcile*, *Read with care* or *Do not rely on this*. When the data cannot support an answer the breakdown is held back and the app says why.
- **Maths that adds up.** Totals are added from each file separately, with exact decimals. Every record is in exactly one class. What no record accounts for is always shown as *Unexplained*.
- **From a number to its rows.** Click a contribution to see only its records. Click a record to see both versions side by side.
- **Reproducible output.** A one-file HTML report and CSV files, plus a manifest with file fingerprints, settings and app version. The command line reruns a manifest and says whether the results are identical.
- **Private by design.** It runs on your computer. No account, no upload, no telemetry, no network requests.

| Held back when the data can't support an answer | The exported report |
|---|---|
| ![Metricroot marking a comparison as not reliable and holding back the breakdown](docs/images/held-back.png) | ![A Metricroot report with the verdict, totals and reconciliation table](docs/images/report.png) |

## Install

**Mac (Apple silicon, macOS 14.4 or later):**

1. Download `Metricroot-0.1.0-macos-arm64.dmg` from the [Alpha 1 release](https://github.com/trishsai/metricroot/releases/tag/v0.1.0), and optionally check it against `SHA256SUMS` with `shasum -a 256 -c SHA256SUMS`.
2. Open the disk image and drag Metricroot to Applications.
3. Open it. macOS will say it could not verify the app, because it is not notarised yet. Choose **Done**, then open **System Settings → Privacy & Security** and click **Open Anyway**. Later launches open normally. Details, and the macOS 14 route, are in [Install and build](docs/packaging.md#opening-an-ad-hoc-signed-build).

The first launch can take a few seconds while macOS checks the app. It was measured at 3 to 5 s, and 33 s once on a busy machine. Later launches took 1 to 1.5 s.

**Windows:** there is no download. The engine and its tests run on Windows in CI, but nobody has built or opened the app there. You can try [building it](docs/packaging.md); treat that path as untested.

**From source:** see [Run from source](#run-from-source).

## Two-minute start

1. Open Metricroot. On first launch it opens a sample of made-up orders. Later, use **File → Open Sample**.
2. Click a line under **By kind of change**, or a bar under **By category**. The rows behind it appear below.
3. Click a row to see both versions side by side.
4. For your own data, click **New comparison** and add the **Earlier file** and the **Later file**.
5. Check the column pairs. Tick **Match on** (the column that identifies a record), **Measure** (the number that changed) and any **Group by** columns.
6. Read **Before you run**, then click **Compare**.

![The setup page, with column pairs matched and checks listed](docs/images/setup.png)

The [user guide](docs/user-guide.md) covers every step, including saving a setup and running it on next week's files.

## How it works

```mermaid
flowchart LR
    A[Earlier file] --> I
    B[Later file] --> I
    I["Import<br/>read-only copy named by SHA-256"] --> R["Read into DuckDB<br/>values kept as text, row numbers kept"]
    R --> C["Checks<br/>keys, units, number style, blanks"]
    C --> K["Classify<br/>new, removed, changed, moved, uncertain"]
    K --> M["Reconcile<br/>later = earlier + parts + unexplained"]
    M --> V["Verdict"]
    V --> U["App, report, CSV files, manifest"]
```

- **Engine** (`app/src/metricroot/engine`): Python and DuckDB. Reading, comparing, checks, verdict, exports, storage and a command line. It has no Qt dependency.
- **Bridge** (`bridge`): Qt objects and worker threads, so the interface never waits on a comparison.
- **Interface** (`qml`): Qt Quick screens with the app's own design tokens and components.

The two totals are added up from each file's own rows, not from the matched table. If matching dropped or doubled a row, a total built from the matched table would agree with itself and hide the fault. Because the totals are separate, the check can fail.

```text
later total = earlier total + new + removed + changed + moved
              + entered filter + left filter + uncertain + unexplained
```

[How it works](docs/architecture.md) explains the reading rules, the classification order, why `.xlsx` is read with openpyxl and how reruns are verified.

## Supported files

- CSV and TSV: UTF-8, UTF-16, Windows-1252 and Latin-1; comma, semicolon, tab or pipe.
- Parquet.
- Excel `.xlsx`: one sheet from each file.

Not supported: `.xls`, `.xlsb`, `.ods`, Numbers, JSON, PDF, database files, compressed files and password-protected workbooks. The app says what to do instead.

## Limits

- It compares two files at a time.
- The measure is a sum of one column or a count of records. There are no averages or ratios.
- You need a column, or a set of columns, that identifies each record in both files.
- Only the measure and the **Group by** columns count as a change. A record that differs only in another column is treated as unchanged.
- It does not convert currencies or units.
- `.xlsx` files are much slower to read than CSV or Parquet.

Measured on an Apple M2 with 16 GB: a million rows per file takes about 15 seconds from opening the files to the result, and five million rows takes about 80 seconds and 2.2 GB of memory. These are measurements, not promises. [Measured sizes](docs/performance.md) has the full table.

## Run from source

You need Python 3.12 or later. The builds and tests have been run with Python 3.14, on macOS.

```bash
python3 -m venv ~/metricroot-venv
~/metricroot-venv/bin/python -m pip install -r app/packaging/requirements-build.txt
cd app/src
~/metricroot-venv/bin/python -m metricroot
```

Keep the virtual environment off ExFAT drives, which do not support the links it needs.

There is also a command line, run from `app/src`:

```bash
~/metricroot-venv/bin/python -m metricroot.engine compare --earlier A.csv --later B.csv \
    --key order_id --metric sum:revenue --category region --out results
```

[The example](docs/example/README.md) shows a full run and how to repeat it.

To build the Mac app and disk image, run `app/packaging/build_macos.sh`. [Install and build](docs/packaging.md) lists the steps and settings.

### Settings

| Variable | Effect |
|---|---|
| `METRICROOT_HOME` | Moves the folder where settings, copies of your files and results are kept |

Nothing else is configured by environment variables, and there are no secrets or accounts to set up.

## Tests

From the `app` folder:

```bash
~/metricroot-venv/bin/python -m pytest
```

349 tests cover reading each format, number and date parsing, the checks, classification, reconciliation, hostile input, exports, the bridge between the engine and the interface, and the bundled sample against its known answers. A separate script, `app/tests/perf.py`, produced the performance figures.

## Privacy and security

Metricroot makes no network requests. DuckDB is opened with extension loading turned off. Your files are copied into the app's own folder so a result can be reproduced, and nothing leaves your computer. Report a vulnerability as described in [SECURITY.md](SECURITY.md).

## Project layout

| Path | Contents |
|---|---|
| `app/src/metricroot/engine/` | Reading, comparing, checks and exports |
| `app/src/metricroot/bridge/` | Connects the engine to the interface |
| `app/src/metricroot/qml/` | The interface |
| `app/src/metricroot/sample/` | The made-up sample data and its expected answers |
| `app/tests/` | Tests and the performance script |
| `app/packaging/` | Build scripts for macOS and Windows |
| `app/licenses/` | Licence texts shipped inside the app |
| `site/` | The [website](https://metricroot.vercel.app) (static) |
| `brand/` | Logo files |
| `docs/` | Documentation and a reproducible report example |

## Documentation

- [User guide](docs/user-guide.md)
- [How it works](docs/architecture.md)
- [Measured sizes](docs/performance.md)
- [Install and build](docs/packaging.md)
- [Report example](docs/example/README.md)
- [Changelog](CHANGELOG.md)
- [Third-party notices](THIRD_PARTY_NOTICES.md)

## Contributing

Bug reports and pull requests are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md) first. Please never attach real data to an issue.

## Licence

MIT. See [LICENSE](LICENSE). The libraries and font inside the app have their own licences, listed in [third-party notices](THIRD_PARTY_NOTICES.md).
