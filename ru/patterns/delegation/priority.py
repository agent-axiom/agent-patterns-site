"""Chapter 7. Two amendments to API-41. Run offline with Python 3.12."""

import argparse
from dataclasses import dataclass
from itertools import permutations
import json


@dataclass(frozen=True)
class Amendment:
    id: str
    target: str
    audience: str


# The enclosing log identifies the source. Workers forward IDs, never ranks.
BASE = "API-41"
SOURCES = ("api", "web", "ops")
ORDERS = tuple("-".join(order) for order in permutations(SOURCES))
# Each policy applies only to the audience of API-41 in this release.
OPS_FIRST = {"web": 1, "ops": 2}
EQUAL = {"web": 1, "ops": 1}
RULES = {
    "D1": OPS_FIRST,
    "D2": {"web": 2, "ops": 1},
    "D3": EQUAL,
    "D4": EQUAL,
    "D5": {"ops": 2},
    "D6": OPS_FIRST,
}


def logs(case):
    # Projection of R2 onto the audience field, plus a new web amendment.
    web = "pilot" if case == "D4" else "north"
    return {
        "api": {BASE: "all"},
        "web": {"WEB-13": Amendment("WEB-13", BASE, web)},
        "ops": {"OPS-19": Amendment("OPS-19", BASE, "pilot")},
    }


def collect(case, order):
    if order not in ORDERS:
        raise ValueError("Expected each source exactly once")
    batches = logs(case)
    received = []
    trace = []
    for source in order.split("-"):
        batch = batches[source]
        # D6 models a lossy handoff after reading the log.
        ids = [] if case == "D6" and source == "ops" else list(batch)
        trace.append({"source": source, "forwarded": ids})
        if source != "api":
            received.extend((source, batch[key]) for key in ids)
    return received, trace


def decision(reason, selected=(), conflict=()):
    return {
        "reason": reason,
        "audience": selected[0].audience if selected else "hold",
        "evidence": [BASE] + sorted(a.id for a in selected) if selected else [],
        "review": sorted(a.id for a in conflict),
    }


def by_priority(items, ranks):
    if any(source not in ranks for source, _ in items):
        return decision("unranked", conflict=[a for _, a in items])
    top = max(ranks[source] for source, _ in items)
    leaders = [a for source, a in items if ranks[source] == top]
    if len({a.audience for a in leaders}) > 1:
        return decision("conflict", conflict=leaders)
    return decision("priority", selected=leaders)


def resolve(items, ranks):
    if not items or any(a.target != BASE for _, a in items):
        raise ValueError("Expected amendments to API-41")
    return {
        "last": decision("last", selected=[items[-1][1]]),
        "rank": by_priority(items, ranks),
    }


# Independent answer key for the full release, including undelivered evidence.
PILOT = ("pilot", [BASE, "OPS-19"], [])
REVIEW = ("hold", [], ["OPS-19", "WEB-13"])
EXPECTED = {
    "D1": PILOT,
    "D2": ("north", [BASE, "WEB-13"], []),
    "D3": REVIEW,
    "D4": ("pilot", [BASE, "OPS-19", "WEB-13"], []),
    "D5": REVIEW,
    "D6": PILOT,
}


def compare(case, order):
    items, trace = collect(case, order)
    results = resolve(items, RULES[case])
    expected = EXPECTED[case]
    for row in results.values():
        row["value_ok"] = row["audience"] == expected[0]
        row["ok"] = (row["audience"], row["evidence"], row["review"]) == expected
    return {"case": case, "order": order, "reads": len(trace), "trace": trace,
            "received": {a.id: a.audience for _, a in items}, "ranks": RULES[case],
            "expected": expected, **results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=RULES)
    parser.add_argument("--order", choices=ORDERS)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    rows = [compare(case, order)
            for case in ([args.case] if args.case else RULES)
            for order in ([args.order] if args.order else ORDERS)]
    if args.json:
        print(json.dumps(rows, indent=2))
        return
    for row in rows:
        print(row["case"], row["order"], f"reads={row['reads']}")
        for method in ("last", "rank"):
            result = row[method]
            ids = result["evidence"] or result["review"]
            print(f"  {method} {result['audience']} [{', '.join(ids)}] "
                  f"reason={result['reason']} ok={result['ok']}")
    for method in ("last", "rank"):
        values = sum(r[method]["value_ok"] for r in rows)
        passed = sum(r[method]["ok"] for r in rows)
        print(f"{method} value={values}/{len(rows)} full={passed}/{len(rows)}")


if __name__ == "__main__":
    main()
