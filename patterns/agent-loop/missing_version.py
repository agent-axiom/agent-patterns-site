"""Compare assuming the latest version with stopping at an incomplete link."""

import argparse
import json

from experiment import nonempty, valid_record
from versioned_catalog import START

POLICIES = ("latest", "stop")
# The snapshot supplies this index in advance; it is not another card read.
LATEST = {"orders_day": "v3"}


def catalog(latest_id, explicit=False):
    first = {"id": "C-10", "type": "moved", "next": "orders_day"}
    if explicit:
        first["next_version"] = "v2"
    return {
        START: first,
        ("orders_day", "v2"): {"id": "C-20", "type": "table", "table_id": "tbl_742"},
        ("orders_day", "v3"): {"id": "C-30", "type": "table", "table_id": latest_id},
    }


CASES = {
    "T10": catalog("tbl_951"),
    "T11": catalog("tbl_742"),
    "T12": catalog("tbl_951", explicit=True),
}


def execute(read_catalog, policy, latest_versions, budget=2):
    if policy not in POLICIES or type(budget) is not int or not 1 <= budget <= 9:
        raise ValueError("Expected a known policy and a budget of 1–9 reads")
    name, version = START
    visited = set()
    trace = []
    assumed = False
    target = candidate = pending = None
    while True:
        key = (name, version)
        if key in visited or len(trace) == budget:
            reason = "cycle" if key in visited else "budget"
            pending = {"name": name, "version": version}
            break
        record = read_catalog(name, version)
        visited.add(key)
        step = {"name": name, "version": version, "record": record}
        trace.append(step)
        if record is None:
            reason = "missing"
            break
        if not valid_record("catalog", name, record):
            reason = "invalid"
            break
        if record["type"] == "table":
            table = {"name": name, "version": version, "table_id": record["table_id"]}
            if assumed:
                reason, candidate = "candidate", table
            else:
                reason, target = "found", table
            break
        if not nonempty(record.get("next")):
            reason = "invalid"
            break
        name = record["next"]
        if "next_version" in record:
            version = record["next_version"]
            if not nonempty(version):
                reason = "invalid"
                break
        else:
            version = latest_versions.get(name) if policy == "latest" else None
            if not nonempty(version):
                reason = "missing_version"
                pending = {"name": name, "version": None}
                break
            # Keep the assumption separate from the original card.
            step["assumed_version"] = version
            assumed = True
    return {
        "calls": len(trace), "reason": reason, "confirmed": target is not None,
        "target": target, "candidate": candidate, "pending": pending, "trace": trace,
    }


def compare(case_id=None, budget=2):
    results = []
    for key in [case_id] if case_id else CASES:
        cards = CASES[key]

        def read_catalog(name, version):
            card = cards.get((name, version))
            return card.copy() if card is not None else None

        row = {"id": key}
        for policy in POLICIES:
            row[policy] = execute(read_catalog, policy, LATEST, budget)
        # Only the evaluator knows the intended ID. A match cannot repair the link.
        expected_id = "tbl_742"
        for policy in POLICIES:
            run = row[policy]
            table = run["target"] or run["candidate"]
            run["measurement"] = {
                "expected_id": expected_id,
                "id_match": table["table_id"] == expected_id if table else None,
            }
        results.append(row)
    return {"budget": budget, "results": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASES)
    parser.add_argument("--budget", type=int, choices=range(1, 10), default=2)
    parser.add_argument("--json", action="store_true", help="include raw cards and assumptions")
    args = parser.parse_args()
    result = compare(args.case, args.budget)
    if args.json:
        print(json.dumps(result, indent=2))
        return
    print(f"Read limit per policy: {args.budget}")
    for row in result["results"]:
        for policy in POLICIES:
            run = row[policy]
            print(
                f"{row['id']} {policy}: {run['reason']}, reads={run['calls']}, "
                f"confirmed={run['confirmed']}"
            )
            table = run["target"] or run["candidate"]
            if table:
                print(
                    f"  {table['name']} {table['version']} ({table['table_id']}), "
                    f"id_match={run['measurement']['id_match']}"
                )
            if run["pending"]:
                step = run["pending"]
                print(f"  Not read: {step['name']} {step['version'] or '?'}")


if __name__ == "__main__":
    main()
