"""The bundled sample: two weekly order-book exports of a fictional wholesaler.

Everything here is invented. "Fernhill Supply (fictional)" is not a real
company. Regenerate with ``python -m metricroot.sample.make_sample``.
"""

from pathlib import Path

FOLDER = Path(__file__).resolve().parent
EARLIER = FOLDER / "fernhill-orders-week-11.csv"
LATER = FOLDER / "fernhill-orders-week-12.csv"
EXPECTED = FOLDER / "expected.json"
NAME = "Fernhill Supply (fictional)"

CONFIG = {
    "keys": ["order_id"],
    "metric": {"kind": "sum", "column": "revenue"},
    "categories": ["product", "region", "channel"],
    "mapping": {"region": "sales_region"},
}
