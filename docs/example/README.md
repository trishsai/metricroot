# Report example

Made with the command line from the bundled sample. Fernhill Supply is not a real company and all the data is made up.

| File | Contents |
|---|---|
| `report.html` | The report. Open it in a browser |
| `records.csv` | Every record that differs |
| `summary.csv` | The reconciliation |
| `categories.csv` | The change for each category value |
| `manifest.json` | The files, settings and results, for running it again |

## Create it

Run from the top folder of the repository, with the project's Python environment:

```bash
PYTHONPATH=app/src python -m metricroot.engine compare \
    --earlier app/src/metricroot/sample/fernhill-orders-week-11.csv \
    --later app/src/metricroot/sample/fernhill-orders-week-12.csv \
    --map region=sales_region \
    --key order_id \
    --metric sum:revenue \
    --category product --category region --category channel \
    --name "Fernhill Supply (fictional)" \
    --out docs/example
```

Run ids and times differ each time. The results do not.

## Run it again from the manifest

```bash
PYTHONPATH=app/src python -m metricroot.engine rerun \
    --manifest docs/example/manifest.json \
    --earlier app/src/metricroot/sample/fernhill-orders-week-11.csv \
    --later app/src/metricroot/sample/fernhill-orders-week-12.csv
```

The last line should read:

```text
Results are identical to the manifest.
```

The verdict is **Read with care**. Order FS-10553 appears twice in the later file.
