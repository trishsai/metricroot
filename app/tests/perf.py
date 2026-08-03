"""Performance run. Not collected by pytest.

    python tests/perf.py make ROWS FOLDER      write earlier.csv and later.csv
    python tests/perf.py run FOLDER HOME       drive the app's own objects over them

``run`` goes through the Qt bridge, as the interface does, and also reports the
longest time the UI thread went without handling events.
"""

from __future__ import annotations

import json
import os
import resource
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))


def make(rows: int, folder: Path) -> None:
    """A deterministic order book: 1% removed, 1% new, 2% changed, 0.5% moved, a few duplicate keys."""
    import duckdb

    folder.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    con.execute(f"""
        CREATE TABLE e AS
        SELECT i,
               'FS-' || lpad(i::VARCHAR, 9, '0') AS order_id,
               strftime(DATE '2026-01-01' + ((i * 7) % 270)::INTEGER, '%Y-%m-%d') AS order_date,
               'Product ' || lpad(((i * 31) % 48)::VARCHAR, 2, '0') AS product,
               ['North', 'South', 'East', 'West'][((i * 13) % 4)::INTEGER + 1] AS region,
               ['Online', 'Phone', 'Trade account'][((i * 17) % 3)::INTEGER + 1] AS channel,
               'C' || lpad(((i * 7919) % 90000)::VARCHAR, 5, '0') AS customer_id,
               1 + (i * 37) % 24 AS units,
               ((250 + (i * 101) % 4750) / 100.0)::DECIMAL(10, 2) AS unit_price
        FROM range(1, {rows} + 1) t(i)""")
    con.execute(f"""
        CREATE TABLE l AS
        SELECT i, order_id, order_date, product,
               CASE WHEN i % 200 = 3 THEN CASE region WHEN 'North' THEN 'South' ELSE 'North' END ELSE region END
                   AS region,
               channel, customer_id, CASE WHEN i % 50 = 7 THEN units + 1 ELSE units END AS units, unit_price
        FROM e WHERE i % 100 <> 11
        UNION ALL
        SELECT i + {rows}, 'FS-' || lpad((i + {rows})::VARCHAR, 9, '0'), order_date, product, region, channel,
               customer_id, units, unit_price
        FROM e WHERE i % 100 = 23
        UNION ALL SELECT * FROM (SELECT i, order_id, order_date, product, region, channel, customer_id, units,
                                        unit_price FROM e WHERE i % 100000 = 5)""")
    for table, name in (("e", "earlier"), ("l", "later")):
        target = str(folder / f"{name}.csv").replace("'", "''")
        con.execute(f"COPY (SELECT * EXCLUDE (i), (units * unit_price)::DECIMAL(12, 2) AS revenue FROM {table} "
                    f"ORDER BY i) TO '{target}' (HEADER)")
    con.close()
    for name in ("earlier", "later"):
        path = folder / f"{name}.csv"
        with open(path, "rb") as handle:
            lines = sum(chunk.count(b"\n") for chunk in iter(lambda: handle.read(1 << 20), b""))
        print(f"{name}.csv: {path.stat().st_size:,} bytes, {lines - 1:,} rows")


def peak_gb() -> float:
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak / (1e9 if sys.platform == "darwin" else 1e6)


def run(folder: Path, home: Path) -> None:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtGui import QGuiApplication

    from metricroot.bridge import create_app_object

    qt = QGuiApplication.instance() or QGuiApplication(["perf"])
    home.mkdir(parents=True, exist_ok=True)
    (home / "settings.json").write_text('{"launched": true}', encoding="utf-8")
    app = create_app_object(home)
    errors = []
    app.notice.connect(lambda kind, title, detail, _: kind == "error" and errors.append((title, detail)))
    setup, result = app.property("setup"), app.property("result")
    evidence = result.property("evidence")
    stall = {"worst": 0.0}
    results = []

    def step(name, action, finished):
        stall["worst"] = 0.0
        start = last = time.monotonic()
        action()
        while True:
            qt.processEvents()
            now = time.monotonic()
            stall["worst"], last = max(stall["worst"], now - last), now
            if finished():
                break
            if errors:
                raise SystemExit(f"{name}: {errors[-1]}")
            time.sleep(0.002)
        results.append((name, time.monotonic() - start, stall["worst"], peak_gb()))
        print(f"{name:<34} {results[-1][1]:8.2f} s   longest UI stall {results[-1][2] * 1000:6.0f} ms"
              f"   process peak so far {results[-1][3]:5.2f} GB", flush=True)

    def table_ready():
        return not evidence.property("loading") and not app._runner.active("evidence")

    def cell(row):
        return evidence.data(evidence.index(row, 0))

    app.newComparison()
    for side in ("earlier", "later"):
        step(f"import and profile {side}", lambda side=side: setup.setFile(side, str(folder / f"{side}.csv")),
             lambda side=side: setup.property(side)["state"] == "ready")
    step("match columns and preflight", lambda: None,
         lambda: setup.property("canRun") and not setup.property("preflightBusy"))
    step("compare (and save the run)", setup.run,
         lambda: app.property("page") == "result" and not app.property("busy"))
    rows = evidence.property("rowCountTotal")
    step("page to the middle of the table", lambda: cell(rows // 2), lambda: cell(rows // 2) != "")
    step("sort by key", lambda: evidence.sortBy(0), table_ready)
    step("sort by earlier value", lambda: evidence.sortBy(3), table_ready)
    step("sort by effect", lambda: evidence.sortBy(2), table_ready)
    step("search", lambda: evidence.setSearch("0001234"), table_ready)
    step("clear search", lambda: evidence.setSearch(""), table_ready)
    step("select one category value", lambda: result.select(
        "category", result.property("categories")[0]["key"], ""), table_ready)
    step("switch breakdown dimension", lambda: result.setDimension(1), lambda: result.property("dimension") == 1)
    step("export report", lambda: result.exportReport(str(home / "report.html")),
         lambda: not app.property("busy"))
    step("export all affected rows (CSV)", lambda: result.exportRows(str(home), False),
         lambda: not app.property("busy"))

    summary = result.property("summary")
    print("result:", json.dumps({k: summary[k] for k in ("earlierRowsText", "laterRowsText", "earlierText",
                                                         "laterText", "deltaText", "unexplainedText", "verdict")}))
    print("affected rows in the table:", f"{rows:,}")
    for item in sorted(home.rglob("*")):
        if item.is_file() and not item.name.startswith("._") and item.stat().st_size > 1_000_000:
            print(f"on disk: {item.name[-32:]:<34} {item.stat().st_size:,} bytes")
    app.shutdown()


if __name__ == "__main__":
    if sys.argv[1:2] == ["make"]:
        make(int(sys.argv[2]), Path(sys.argv[3]))
    elif sys.argv[1:2] == ["run"]:
        run(Path(sys.argv[2]), Path(sys.argv[3]))
    else:
        raise SystemExit(__doc__)
