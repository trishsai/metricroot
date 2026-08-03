"""Random small dataset pairs: the engine against a naive Decimal implementation."""

from __future__ import annotations

import os
import random
import re
from collections import Counter, defaultdict
from decimal import ROUND_HALF_UP, Decimal

import pytest
from conftest import write_csv

from metricroot.engine.explore import Selection

CASES = int(os.environ.get("METRICROOT_CASES", "120"))
NULLS = {"", "null", "n/a", "na", "-", "nan", "none"}
AFFECTED = ("new", "removed", "changed", "moved", "entered_filter", "left_filter", "uncertain")


# ------------------------------------------------------------ naive reference

def ref_number(text: str) -> tuple[Decimal | None, int]:
    """(value, 0 readable | 1 blank | 2 unreadable) for the formats generated here."""
    t = text.strip()
    if t.lower() in NULLS:
        return None, 1
    negative = False
    if t.startswith("(") and t.endswith(")"):
        negative, t = True, t[1:-1].strip()
    t = t.replace("$", "").strip()
    if t[:1] in ("-", "+", "\u2212"):
        if negative:
            return None, 2
        negative, t = t[0] != "+", t[1:].strip()
    elif t.endswith("-"):
        negative, t = True, t[:-1].strip()
    if not re.fullmatch(r"(\d{1,3}(,\d{3})+|\d+)(\.\d*)?([eE][+-]?\d+)?", t):
        return None, 2
    value = Decimal(t.replace(",", "")).quantize(Decimal("1e-10"), rounding=ROUND_HALF_UP)
    return -value if negative else value, 0


def ref_passes(row: dict, filters: list[dict]) -> bool:
    for f in filters:
        text = row[f["column"]].strip()
        op, wanted = f["op"], f["value"]
        if f["column"] == "revenue":
            value, state = ref_number(row["revenue"])
            target = Decimal(wanted)
            ok = {"gt": state == 0 and value > target, "le": state == 0 and value <= target,
                  "ne": not (state == 0 and value == target), "blank": state == 1}[op]
        else:
            ok = {"eq": text == wanted, "ne": text != wanted, "blank": text == "", "not_blank": text != "",
                  "in": text in [p.strip() for p in wanted.split(",")],
                  "contains": wanted.lower() in row[f["column"]].lower()}[op]
        if not ok:
            return False
    return True


def reference(earlier: list[dict], later: list[dict], keys, cats, filters, count: bool) -> dict:
    def key_of(row):
        parts = []
        for k in keys:
            part = row[k].strip()
            if part.lower() in ("", "null", "n/a"):
                return None
            parts.append(part)
        return tuple(parts)

    def value_of(row):
        return (Decimal(1), 0) if count else ref_number(row["revenue"])

    def cat(row, c):
        return row[c] if row[c].strip() else ""

    sides = []
    for rows in (earlier, later):
        sides.append([{"row": i, "key": key_of(r), "value": value_of(r), "in": ref_passes(r, filters),
                       "cats": [cat(r, c) for c in cats]} for i, r in enumerate(rows, start=2)])
    counts = [Counter(x["key"] for x in side if x["key"] is not None) for side in sides]
    repeated = {k for c in counts for k, n in c.items() if n > 1}

    def amount(x):
        return x["value"][0] if x and x["value"][0] is not None else Decimal(0)

    pairs = []
    singles = [{}, {}]
    for index, side in enumerate(sides):
        for x in side:
            if x["key"] is None or x["key"] in repeated:
                pairs.append((x, None, True) if index == 0 else (None, x, True))
            else:
                singles[index][x["key"]] = x
    for key in set(singles[0]) | set(singles[1]):
        pairs.append((singles[0].get(key), singles[1].get(key), False))

    records = {}
    table = [defaultdict(lambda: defaultdict(Decimal)) for _ in cats]
    for e, l, solo in pairs:
        e_in, l_in = bool(e and e["in"]), bool(l and l["in"])
        ve, vl = amount(e) if e_in else Decimal(0), amount(l) if l_in else Decimal(0)
        if not e_in and not l_in:
            cls = "excluded"
        elif solo or (e_in and e["value"][1] == 2) or (l_in and l["value"][1] == 2):
            cls = "uncertain"
        elif e is None:
            cls = "new"
        elif l is None:
            cls = "removed"
        elif not l_in:
            cls = "left_filter"
        elif not e_in:
            cls = "entered_filter"
        elif e["cats"] != l["cats"]:
            cls = "moved"
        elif amount(e) != amount(l):
            cls = "changed"
        else:
            cls = "unchanged"
        records[(e["row"] if e else None, l["row"] if l else None)] = (cls, vl - ve)
        for i in range(len(cats)):
            a = e["cats"][i] if e else None
            b = l["cats"][i] if l else None
            add = table[i]
            if cls == "new":
                add[b]["new"] += vl
            elif cls == "removed":
                add[a]["removed"] -= ve
            elif cls == "entered_filter":
                add[b]["entered_filter"] += vl
            elif cls == "left_filter":
                add[a]["left_filter"] -= ve
            elif cls == "uncertain":
                if l_in:
                    add[b]["uncertain"] += vl
                if e_in:
                    add[a]["uncertain"] -= ve
            elif cls == "moved" and a != b:
                add[b]["moved_in"] += vl
                add[a]["moved_out"] -= ve
            elif cls in ("moved", "changed") and vl != ve:
                add[b]["changed"] += vl - ve

    totals = [sum((amount(x) for x in side if x["in"]), Decimal(0)) for side in sides]
    values = []
    for i in range(len(cats)):
        sums = [defaultdict(Decimal), defaultdict(Decimal)]
        for index, side in enumerate(sides):
            for x in side:
                if x["in"]:
                    sums[index][x["cats"][i]] += amount(x)
        names = set(sums[0]) | set(sums[1]) | set(table[i])
        values.append({n: (sums[0][n], sums[1][n], {k: v for k, v in table[i][n].items()}) for n in names})
    return {"records": records, "earlier": totals[0], "later": totals[1], "categories": values}


# ------------------------------------------------------------------ generator

def random_value(rng: random.Random) -> str:
    pick = rng.random()
    cents = Decimal(rng.randint(-20000, 500000)) / 100
    if pick < 0.45:
        return f"{cents:.2f}"
    if pick < 0.55:
        return str(rng.randint(-5, 9))
    if pick < 0.62:
        return f"{Decimal(rng.randint(100000, 999999999)) / 100:,.2f}"
    if pick < 0.67:
        return f"({abs(cents):.2f})"
    if pick < 0.70:
        return f" ${abs(cents):.2f} "
    if pick < 0.73:
        return f"{abs(cents):.2f}-"
    if pick < 0.76:
        return rng.choice(["0.1", "0.2", "0.3", "0.30000000000000004", "1.5E+3", "0.00000000005"])
    if pick < 0.88:
        return rng.choice(["", "", "NULL", "N/A", "-", "0", "0.00"])
    return rng.choice(["abc", "12,34", "1.2.3", "#REF!", "--5", "(-3)", "=1+1"])


CATEGORY_VALUES = ["North", "South", "East", "north ", "North", "", "  ", "(blank)", "Zürich", "O'Brien",
                   'say "hi"', "a,b", "=cmd|x", "<b>x</b>"]


def random_row(rng: random.Random, pool: list[str], composite: bool) -> dict:
    key = rng.choice(pool) if rng.random() > 0.06 else rng.choice(["", "  ", "NULL"])
    return {"id": key, "part": rng.choice(["a", "b"]) if composite else "a",
            "region": rng.choice(CATEGORY_VALUES), "team": rng.choice(["red", "blue", "", "green"]),
            "revenue": random_value(rng)}


def random_pair(rng: random.Random):
    composite = rng.random() < 0.25
    size = rng.randint(1, 30)
    pool = [f"{i:04d}" for i in range(int(size * rng.choice([1, 1.5, 4])) + 1)]
    unique = rng.random() < 0.6
    if unique:
        earlier = [random_row(rng, pool, composite) for _ in range(size)]
        seen = set()
        earlier = [r for r in earlier if not ((r["id"], r["part"]) in seen or seen.add((r["id"], r["part"])))]
    else:
        earlier = [random_row(rng, pool, composite) for _ in range(size)]
    later = []
    for row in earlier:
        roll = rng.random()
        if roll < 0.12:
            continue
        new = dict(row)
        if roll < 0.35:
            new["revenue"] = random_value(rng)
        if 0.30 < roll < 0.50:
            new[rng.choice(["region", "team"])] = rng.choice(CATEGORY_VALUES)
        later.append(new)
        if roll > 0.97:
            later.append(dict(new))
    later += [random_row(rng, pool, composite) for _ in range(rng.randint(0, 6))]
    rng.shuffle(later)
    if not later:
        later = [dict(earlier[0])]
    keys = ["id", "part"] if composite else ["id"]
    cats = rng.choice([[], ["region"], ["region", "team"], ["team", "region"]])
    filters = []
    if rng.random() < 0.3:
        filters.append(rng.choice([
            {"column": "team", "op": "eq", "value": "red"}, {"column": "team", "op": "ne", "value": "red"},
            {"column": "region", "op": "blank", "value": ""}, {"column": "region", "op": "not_blank", "value": ""},
            {"column": "region", "op": "in", "value": "North, East"},
            {"column": "region", "op": "contains", "value": "NORTH"},
            {"column": "revenue", "op": "gt", "value": "0"}, {"column": "revenue", "op": "le", "value": "100"},
            {"column": "revenue", "op": "ne", "value": "0"}]))
    if rng.random() < 0.05:
        filters.append({"column": "team", "op": "ne", "value": "blue"})
    return earlier, later, keys, cats, filters


HEADER = ["id", "part", "region", "team", "revenue"]


@pytest.mark.parametrize("seed", range(CASES))
def test_against_reference(seed, tmp_path, run_files):
    rng = random.Random(seed)
    earlier, later, keys, cats, filters = random_pair(rng)
    count = rng.random() < 0.08
    if count:
        filters = [f for f in filters if f["column"] != "revenue"]
    a = write_csv(tmp_path / "a.csv", HEADER, [[r[h] for h in HEADER] for r in earlier])
    b = write_csv(tmp_path / "b.csv", HEADER, [[r[h] for h in HEADER] for r in later])
    expected = reference(earlier, later, keys, cats, filters, count)
    run = run_files(a, b, keys=keys, metric=None if count else "revenue", categories=cats, filters=filters,
                    number_style="1,234.56", mapping={h: h for h in HEADER})
    totals = {k: Decimal(v) for k, v in run.outcome["totals"].items()}

    # Every record: same pairing, same class, same effect.
    found = {(e, l): (cls, effect) for cls, e, l, effect, _ in run.records()}
    assert found == expected["records"]

    # The total identity, with the totals aggregated on their own.
    assert totals["earlier"] == expected["earlier"]
    assert totals["later"] == expected["later"]
    buckets = sum((Decimal(x["effect"]) for x in run.outcome["buckets"]), Decimal(0))
    assert totals["later"] == totals["earlier"] + buckets + totals["unexplained"]
    assert totals["unexplained"] == 0
    for bucket in run.outcome["buckets"]:
        members = [effect for cls, effect in expected["records"].values() if cls == bucket["id"]]
        assert (bucket["count"], Decimal(bucket["effect"])) == (len(members), sum(members, Decimal(0)))

    # Every per-category identity.
    for index, _ in enumerate(cats):
        rows = {r["key"]: r for r in run.analysis.category_rows(index, limit=None)}
        want = expected["categories"][index]
        want = {("" if k is None else k): v for k, v in want.items()}
        assert set(rows) == set(want)
        for name, (before, after, parts) in want.items():
            row = rows[name]
            got = {k: v[0] for k, v in row["components"].items()}
            assert (row["earlier"], row["later"]) == (before, after), name
            assert {k: v for k, v in got.items() if v} == {k: v for k, v in parts.items() if v}, name
            assert after - before == sum(got.values(), Decimal(0)), name
            assert run.analysis.selection_summary(Selection("category", name, "", index)) == (
                row["count"], row["delta"])
        assert sum((r["delta"] for r in rows.values()), Decimal(0)) == totals["delta"]
    assert all(d["reconciles"] for d in run.outcome["dimensions"])
    assert run.check("accounting") is None
    assert run.analysis.selection_summary(Selection())[1] == totals["delta"]
    assert run.analysis.selection_summary(Selection())[0] == sum(
        1 for cls, _ in expected["records"].values() if cls in AFFECTED)
