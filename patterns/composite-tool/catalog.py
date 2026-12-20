"""Compare three tool menus for February. Run offline with Python 3.12."""

import argparse
import json
from dataclasses import dataclass

from experiment import ROOT, Tools, load_json


PERIOD = "2026-02"
# Separate teaching fixture, grouped by placement date at the same cutoff.
# The number returned from this cohort cannot be inferred from data.json.
PLACED = {"orders": 125, "returned": 5}


@dataclass(frozen=True)
class Card:
    name: str
    kind: str
    basis: str
    tags: tuple[str, ...]


# Stable order also breaks search ties. Only the legacy cards use "orders".
CATALOG = (
    Card("placed_rate", "rate", "placed", ("returns", "rate", "placed", "orders")),
    Card("delivered_rate", "rate", "delivered", ("returns", "rate", "delivered")),
    Card("placed_count", "count", "placed", ("returns", "count", "placed", "orders")),
    Card("delivered_count", "count", "delivered", ("returns", "count", "delivered")),
)
MODES = ("full", "search", "specialist")


@dataclass(frozen=True)
class Query:
    kind: str
    basis: str | None
    terms: tuple[str, ...]


# Shared, manually parsed inputs. The selector never receives a case ID or a reference.
QUERIES = {
    "K1": Query("rate", "delivered", ("returns", "rate", "delivered")),
    "K2": Query("rate", None, ("returns", "rate", "orders")),
    "K3": Query("rate", "placed", ("returns", "rate", "placed")),
    "K4": Query("rate", "delivered", ("returns", "rate", "delivered", "orders")),
    "K5": Query("count", "delivered", ("returns", "count", "delivered")),
}
# The report defaults to delivery month when no basis is specified.
EXPECTED = {
    "K1": ("delivered_rate", 10, "%"),
    "K2": ("delivered_rate", 10, "%"),
    "K3": ("placed_rate", 4, "%"),
    "K4": ("delivered_rate", 10, "%"),
    "K5": ("delivered_count", 10, "orders"),
}


def menu(mode, query, k):
    if mode == "full":
        return CATALOG
    if mode == "specialist":
        return tuple(card for card in CATALOG if card.basis == "delivered")
    if mode != "search" or not 1 <= k <= len(CATALOG):
        raise ValueError("Expected search with 1 <= k <= 4")
    terms = set(query.terms)
    ranked = sorted(CATALOG, key=lambda card: -len(terms.intersection(card.tags)))
    return tuple(ranked[:k])


def choose(query, cards, use_default):
    basis = query.basis or ("delivered" if use_default else None)
    for card in cards:
        if card.kind == query.kind and (basis is None or card.basis == basis):
            return card
    return None


def execute(card, data):
    if card.basis == "placed":
        returned, orders = PLACED["returned"], PLACED["orders"]
        if card.kind == "rate":
            return 100 * returned / orders, "%"
        return returned, "orders"
    tools = Tools(data)
    if card.kind == "rate":
        result = tools.get_return_rate(PERIOD, "total")
        return result["values"][0]["value"], result["unit"]
    return tools.get_counts(PERIOD, "total")[0]["returned"], "orders"


def run(mode, query, data, k, use_default):
    cards = menu(mode, query, k)
    card = choose(query, cards, use_default)
    value, unit = execute(card, data) if card else (None, None)
    return {
        "visible": [c.name for c in cards],
        "selected": card.name if card else None,
        "value": value,
        "unit": unit,
        "calls": int(mode == "search") + int(card is not None),
    }


def assess(row, expected):
    if expected[0] not in row["visible"]:
        return "missing"
    if row["selected"] != expected[0]:
        return "choice"
    if (row["value"], row["unit"]) != expected[1:]:
        return "value"
    return "ok"


def compare(k=1, use_default=False, case=None):
    data = load_json(ROOT / "data.json")
    rows, totals = {}, {}
    for mode in MODES:
        results = {}
        for key in ([case] if case else QUERIES):
            row = run(mode, QUERIES[key], data, k, use_default)
            row["grade"] = assess(row, EXPECTED[key])
            results[key] = row
        rows[mode] = results
        totals[mode] = {
            "available": sum(r["grade"] != "missing" for r in results.values()),
            "selected": sum(r["selected"] == EXPECTED[key][0] for key, r in results.items()),
            "correct": sum(r["grade"] == "ok" for r in results.values()),
            "cards": sum(len(r["visible"]) for r in results.values()),
            "calls": sum(r["calls"] for r in results.values()),
        }
    return {"k": k, "use_default": use_default, "rows": rows, "totals": totals}


def bundle():
    return {
        "catalog": {c.name: c.tags for c in CATALOG},
        "queries": {key: q.terms for key, q in QUERIES.items()},
        "expected": EXPECTED,
        "runs": [compare(k, rule) for k in range(1, len(CATALOG) + 1) for rule in (False, True)],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=QUERIES)
    parser.add_argument("--k", type=int, choices=range(1, len(CATALOG) + 1), default=1)
    parser.add_argument("--default-delivery", action="store_true", help="Use delivery month if omitted")
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--json", action="store_true")
    output.add_argument("--bundle", action="store_true", help="Export all settings for the browser")
    args = parser.parse_args()
    if args.bundle:
        print(json.dumps(bundle()))
        return
    report = compare(args.k, args.default_delivery, args.case)
    if args.json:
        print(json.dumps(report, indent=2))
        return
    for mode, results in report["rows"].items():
        print(mode, " ".join(f"{key}={value}" for key, value in report["totals"][mode].items()))
        for key, row in results.items():
            answer = f'{row["selected"]} {row["value"]:g} {row["unit"]}' if row["selected"] else "stop"
            print(f'  {key} {", ".join(row["visible"])} -> {answer} [{row["grade"]}]')


if __name__ == "__main__":
    main()
