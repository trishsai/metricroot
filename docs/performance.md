# Measured sizes

These are measurements from one machine. They are not limits or promises.

## Machine

Apple M2 (8 cores), 16 GB memory, macOS 15.6.1, internal SSD. Python 3.14, DuckDB 2.0.1, PySide6 6.12.1. Measured 25 December 2026, from source, not from a packaged build.

## Public files, through the command line

The times include export.

| Data | Size of each file | Rows | Total time |
|---|---|---|---:|
| Our World in Data energy, two published versions, CSV | 9.2 MB | 23,232 and 23,377 (130 columns) | 5.0 s |
| The same dataset as .xlsx | 7.5 and 7.6 MB | 17,432 and 17,467 | 16.9 s |
| OurAirports, CSV | 12.8 MB | 86,597 and 86,601 | 8.2 s |
| NYC yellow taxi, January and February 2024, Parquet | 50 MB | about 3 million | 172 s |

The taxi time includes writing 5.9 million evidence rows to CSV. Those two files are two different months, not two versions of one table, so Metricroot marks the result **Do not rely on this**. It is here as a size measurement only.

The same taxi pair in the app: 10.0 s to read and check both files, 16.5 s to compare them, a longest interface stall of 28 ms, and 0.4 s to cancel a comparison part way.

## Generated files, through the app

The data is a made-up order book with 9 columns. Against the earlier file, the later one removes 1% of rows, adds 1%, changes 2%, moves 0.5% to another region and repeats a few keys. Key: order id. Measure: sum of revenue. Categories: product, region, channel.

Other work was running on the machine, with a one-minute load average of 6 to 9. One earlier 5 million row run, made while the load average was above 40, took four times as long to compare and had one 1.1 s interface stall. Treat the times as a guide.

| Pair | File | Bytes | Rows |
|---|---|---:|---:|
| 1M | earlier.csv | 71,741,968 | 1,000,000 |
| 1M | later.csv | 71,748,955 | 1,000,010 |
| 5M | earlier.csv | 358,709,467 | 5,000,000 |
| 5M | later.csv | 358,744,384 | 5,000,050 |

"Longest stall" is the longest the interface went without responding during a step.

| Step | 1M seconds | 1M longest stall | 5M seconds | 5M longest stall |
|---|---:|---:|---:|---:|
| Import and profile, earlier | 3.30 | 13 ms | 15.88 | 14 ms |
| Import and profile, later | 3.86 | 12 ms | 19.01 | 28 ms |
| Match columns and preflight checks | 1.96 | 13 ms | 12.12 | 39 ms |
| Compare, and save the run | 5.26 | 16 ms | 32.75 | 50 ms |
| Page to the middle of the table | 0.04 | 14 ms | 0.07 | 14 ms |
| Sort by key | 0.10 | 15 ms | 0.22 | 15 ms |
| Sort by earlier value | 0.06 | 9 ms | 0.22 | 16 ms |
| Sort by effect | 0.06 | 15 ms | 0.15 | 14 ms |
| Search | 0.06 | 10 ms | 0.27 | 14 ms |
| Clear search | 0.06 | 15 ms | 0.20 | 15 ms |
| Open one category value | 0.12 | 15 ms | 0.42 | 15 ms |
| Switch breakdown column | 0.06 | 15 ms | 0.22 | 16 ms |
| Export report (HTML) | 0.08 | 5 ms | 0.27 | 13 ms |
| Export all affected rows (CSV) | 1.33 | 18 ms | 7.65 | 63 ms |
| Whole session, wall clock | 16.7 | | 89.9 | |

Sorting and searching work over the affected rows (45,030 for 1M, 225,150 for 5M), not over every row of the files.

### Memory and disk

| | 1M | 5M |
|---|---:|---:|
| Maximum resident set size | 0.85 GB | 2.18 GB |
| Peak memory footprint | 0.32 GB | 1.93 GB |
| analysis.duckdb | 163 MB | 807 MB |
| Stored copies of both files | 143 MB | 717 MB |
| Setup scratch space, removed on exit | 186 MB | 923 MB |
| records.csv, all affected rows | 9 MB | 45 MB |

### Results

| | 1M | 5M |
|---|---:|---:|
| Earlier total | 328,066,999.88 | 1,640,324,882.26 |
| Later total | 328,608,480.84 | 1,643,028,751.66 |
| Change | +541,480.96 | +2,703,869.40 |
| Unexplained | 0.00 | 0.00 |

## Other formats

| Input | Time |
|---|---:|
| .xlsx, 200,000 rows by 9 columns (10,317,207 bytes), import | 14.1 s |
| .xlsx, two sheets of about 17,400 rows by 122 columns, import both | 14.1 s |
| Parquet, 2.96 million and 3.01 million rows by 19 columns, import both | 7.7 s |
| Parquet, the same pair, compare (almost every row new or removed) | 16.2 s |

.xlsx is the slow format, at about 130,000 cells a second here. A sheet of a million rows would take over a minute to import. It runs in the background and can be cancelled.

## How to repeat the generated runs

From the `app` folder, with the project's Python environment:

```bash
python tests/perf.py make 1000000 FOLDER
/usr/bin/time -l python tests/perf.py run FOLDER APP_HOME
```

`FOLDER` receives the two files. `APP_HOME` is an empty folder used in place of your Metricroot data. Put both outside the repository. `run` drives the same Qt objects the interface uses, without a window, so each time includes saving the run. `/usr/bin/time -l` is the macOS form.
