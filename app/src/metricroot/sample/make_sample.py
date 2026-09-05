"""Write the sample files and their ground truth.

The ground truth is worked out here with nothing but Python and ``decimal``.
It deliberately does not import the engine that it is used to test.
"""

from __future__ import annotations

import csv
import datetime as dt
import json
import random
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

FOLDER = Path(__file__).resolve().parent

COLUMNS = ["order_id", "order_date", "product", "region", "channel", "units", "unit_price", "revenue"]
PRODUCTS = [  # name, unit price, how often it is ordered
    ("Stoneware mug set", "18.50", 26), ("Linen tea towels", "9.75", 22), ("Oak serving board", "32.00", 16),
    ("Enamel saucepan", "27.40", 14), ("Glass storage jars", "14.20", 24), ("Beeswax candles", "7.90", 24),
    ("Ceramic planter", "21.60", 16), ("Wool throw", "64.00", 12),
]
REGIONS = ["North", "South", "East", "West"]
CHANNELS = ["Trade account", "Online", "Phone"]

STAR = "Wool throw"  # the line that stands out: several of its orders are cancelled
REMOVED_STAR = 6
REMOVED_OTHER = 4
NEW = 17


def money(units: int, price: str) -> str:
    return f"{units * Decimal(price):.2f}"


def make_order(rng: random.Random, number: int, day: dt.date, product: tuple | None = None,
               units: int | None = None) -> dict:
    name, price, _ = product or rng.choices(PRODUCTS, weights=[p[2] for p in PRODUCTS])[0]
    units = units or rng.choice([4, 6, 8, 10, 12, 12, 16, 20, 24])
    return {"order_id": f"FS-{number:05d}", "order_date": day.isoformat(), "product": name,
            "region": rng.choice(REGIONS), "channel": rng.choices(CHANNELS, weights=[6, 3, 1])[0],
            "units": str(units), "unit_price": price, "revenue": money(units, price)}


def build() -> tuple[list[dict], list[dict]]:
    rng = random.Random(20260311)
    start = dt.date(2026, 2, 9)
    earlier = [make_order(rng, 10421 + i, start + dt.timedelta(days=i * 33 // 180)) for i in range(180)]
    later = [dict(row) for row in earlier]
    by_id = {row["order_id"]: row for row in later}
    pool = [row["order_id"] for row in earlier]
    rng.shuffle(pool)

    def take(count: int, allow) -> list[dict]:
        chosen = []
        for ident in list(pool):
            if len(chosen) == count:
                break
            if allow(by_id[ident]):
                chosen.append(by_id[ident])
                pool.remove(ident)
        if len(chosen) != count:
            raise RuntimeError("the sample could not be built")
        return chosen

    # One price correction and one order whose units rose.
    priced = take(1, lambda r: r["product"] == "Oak serving board" and int(r["units"]) >= 12)[0]
    priced["unit_price"] = "29.50"
    priced["revenue"] = money(int(priced["units"]), "29.50")
    more = take(1, lambda r: r["product"] == "Stoneware mug set")[0]
    more["units"] = str(int(more["units"]) + 18)
    more["revenue"] = money(int(more["units"]), more["unit_price"])
    # A handful of ordinary amendments, some down.
    for row, step in zip(take(5, lambda r: int(r["units"]) >= 10 and r["product"] != STAR), [-6, 4, -4, 8, -8]):
        row["units"] = str(int(row["units"]) + step)
        row["revenue"] = money(int(row["units"]), row["unit_price"])
    # Four orders handed to another region; one of them also changed value.
    moved = take(4, lambda r: r["product"] != STAR and int(r["units"]) >= 8)
    for index, row in enumerate(moved):
        row["region"] = {"North": "West", "West": "South", "South": "East", "East": "North"}[row["region"]]
        if index == 0:
            row["units"] = str(int(row["units"]) + 6)
            row["revenue"] = money(int(row["units"]), row["unit_price"])
    # One order was exported twice.
    twice = take(1, lambda r: r["product"] == "Enamel saucepan")[0]
    # Cancelled orders, most of the value in one product line.
    gone = take(REMOVED_STAR, lambda r: r["product"] == STAR and int(r["units"]) >= 10)
    gone += take(REMOVED_OTHER, lambda r: r["product"] != STAR)
    cancelled = {row["order_id"] for row in gone}
    later = [row for row in later if row["order_id"] not in cancelled]
    later.insert(later.index(twice) + 1, dict(twice))
    # New orders, all for other lines.
    for i in range(NEW):
        day = start + dt.timedelta(days=34 + i // 4)
        product = rng.choice([p for p in PRODUCTS if p[0] != STAR])
        later.append(make_order(rng, 10601 + i, day, product, rng.choice([8, 10, 12, 16, 20, 24])))

    renamed = [{("sales_region" if k == "region" else k): v for k, v in row.items()} for row in later]
    return earlier, renamed


def write(path: Path, rows: list[dict]) -> None:
    with open(path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def ground_truth(earlier: list[dict], later: list[dict]) -> dict:
    """The answer, the slow and obvious way."""
    later = [{("region" if k == "sales_region" else k): v for k, v in row.items()} for row in later]
    categories = ["product", "region", "channel"]
    seen_e, seen_l = defaultdict(list), defaultdict(list)
    for number, row in enumerate(earlier, start=2):
        seen_e[row["order_id"]].append((number, row))
    for number, row in enumerate(later, start=2):
        seen_l[row["order_id"]].append((number, row))

    records = []  # (class, id, earlier row, later row)
    for ident in sorted(set(seen_e) | set(seen_l)):
        a, b = seen_e.get(ident, []), seen_l.get(ident, [])
        if len(a) > 1 or len(b) > 1:
            records += [("uncertain", ident, item, None) for item in a]
            records += [("uncertain", ident, None, item) for item in b]
            continue
        e, l = (a or [None])[0], (b or [None])[0]
        if e is None:
            kind = "new"
        elif l is None:
            kind = "removed"
        elif any(e[1][c] != l[1][c] for c in categories):
            kind = "moved"
        elif Decimal(e[1]["revenue"]) != Decimal(l[1]["revenue"]):
            kind = "changed"
        else:
            kind = "unchanged"
        records.append((kind, ident, e, l))

    def value(item) -> Decimal:
        return Decimal(item[1]["revenue"]) if item else Decimal(0)

    total_e = sum(Decimal(r["revenue"]) for r in earlier)
    total_l = sum(Decimal(r["revenue"]) for r in later)
    classes = {}
    for kind in ["new", "removed", "changed", "moved", "uncertain", "unchanged"]:
        found = [r for r in records if r[0] == kind]
        classes[kind] = {"count": len(found), "effect": f"{sum((value(r[3]) - value(r[2]) for r in found), Decimal(0)):.2f}",
                         "ids": sorted({r[1] for r in found}) if kind != "unchanged" else []}

    breakdown = {}
    for column in categories:
        table = defaultdict(lambda: defaultdict(Decimal))
        for kind, _, e, l in records:
            ve = e[1][column] if e else None
            vl = l[1][column] if l else None
            if kind == "new":
                table[vl]["new"] += value(l)
            elif kind == "removed":
                table[ve]["removed"] -= value(e)
            elif kind == "uncertain":
                if l:
                    table[vl]["uncertain"] += value(l)
                if e:
                    table[ve]["uncertain"] -= value(e)
            elif kind == "moved" and ve != vl:
                table[vl]["moved_in"] += value(l)
                table[ve]["moved_out"] -= value(e)
            elif kind in ("changed", "moved") and value(l) != value(e):
                table[vl]["changed"] += value(l) - value(e)
        values = {r[column] for r in earlier} | {r[column] for r in later}
        breakdown[column] = {}
        for name in sorted(values):
            before = sum((Decimal(r["revenue"]) for r in earlier if r[column] == name), Decimal(0))
            after = sum((Decimal(r["revenue"]) for r in later if r[column] == name), Decimal(0))
            breakdown[column][name] = {
                "earlier": f"{before:.2f}", "later": f"{after:.2f}", "delta": f"{after - before:.2f}",
                "components": {k: f"{v:.2f}" for k, v in sorted(table[name].items())},
            }

    return {
        "earlierRows": len(earlier), "laterRows": len(later),
        "earlierTotal": f"{total_e:.2f}", "laterTotal": f"{total_l:.2f}", "delta": f"{total_l - total_e:.2f}",
        "unexplained": "0.00", "verdict": "caution", "classes": classes, "categories": breakdown,
    }


def main(folder: Path = FOLDER) -> dict:
    earlier, later = build()
    write(folder / "fernhill-orders-week-11.csv", earlier)
    write(folder / "fernhill-orders-week-12.csv", later)
    truth = ground_truth(earlier, later)
    # newline="\n": the same bytes on every platform
    with open(folder / "expected.json", "w", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(truth, indent=2) + "\n")
    return truth


if __name__ == "__main__":
    truth = main()
    print(json.dumps({k: v for k, v in truth.items() if k != "categories"}, indent=1))
