# Changelog

All notable changes are listed here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Versions are 0.x while the project is in alpha.

## [0.1.0] - 2026-12-25 (Alpha 1)

First usable release, for Apple silicon Macs.

### Added

- Compare two versions of a CSV, TSV, Parquet or `.xlsx` file, locally and offline.
- Column pairing by name and by likeness, with the confidence shown.
- Key of one or more columns, a measure that is a sum or a count, category columns and filters for text, numbers and dates.
- Data checks shown before the explanation, each with its rows, and a verdict: *Totals reconcile*, *Read with care* or *Do not rely on this*. The breakdown is held back when the data cannot support it.
- Exact-decimal reconciliation with the two totals added independently, and an always-visible *Unexplained* line.
- By kind of change and by category views that link to the exact evidence rows, with record details side by side.
- HTML report, CSV export, and a manifest with file fingerprints for reruns. A command line (`python -m metricroot.engine`) that runs a comparison and reruns a manifest.
- Saved setups that run again on the next pair of files.
- Light and dark mode, reduced motion, full keyboard navigation.
- A bundled made-up sample, opened on first launch.
- macOS build script producing `Metricroot-0.1.0-macos-arm64.dmg`, and a website.

### Known limits

- No Windows build has been produced; the tests pass on Windows in CI, but the packaging scripts and the app window have never been run there. No Intel build. The Mac app is not notarised.
- No averages or ratios. No `.xls`, `.ods`, JSON or database sources. No PDF export.
- `.xlsx` files are slow to read compared with CSV and Parquet.
