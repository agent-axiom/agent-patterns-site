"""Compare two cycle checks on a versioned catalog. All reads are local."""

import argparse
import json

from experiment import nonempty, valid_record

MODES = ("name", "name_version")
START = ("sales_daily", "v1")


def moved(record_id, name, version):
    return {"id": record_id, "type": "moved", "next": name, "next_version": version}


# Each case is a separate, fixed catalog. Versions are opaque labels.
CASES = {
    "T7": {
        ("sales_daily", "v1"): moved("C-10", "orders_day", "v1"),
        ("orders_day", "v1"): moved("C-20", "sales_daily", "v2"),
        ("sales_daily", "v2"): {"id": "C-30", "type": "table", "table_id": "tbl_742"},
    },
    "T8": {
        ("sales_daily", "v1"): moved("C-10", "orders_day", "v1"),
        ("orders_day", "v1"): moved("C-20", "sales_daily", "v1"),
    },
    "T9": {
        ("sales_daily", "v1"): moved("C-10", "orders_day", "v1"),
        ("orders_day", "v1"): moved("C-20", "sales_daily", "v2"),
        ("sales_daily", "v2"): moved("C-30", "orders_day", "v2"),
        ("orders_day", "v2"): moved("C-40", "sales_daily", "v3"),
        ("sales_daily", "v3"): {"id": "C-50", "type": "table", "table_id": "tbl_742"},
    },
}


def update_streak(edges, streak, source, destination):
    edge = (source, destination)
    if edge in edges:
        return streak + 1
    edges.add(edge)
    return 0


def execute(read_catalog, mode, budget=3, *, patience=None):
    if mode not in MODES or type(budget) is not int or not 1 <= budget <= 9:
        raise ValueError("Expected a known mode and a budget of 1–9 reads")
    if patience is not None and (type(patience) is not int or patience < 1):
        raise ValueError("Expected a positive threshold")
    edges = set()
    streak = 0
    name, version = START
    visited = set()
    trace = []
    target = pending = None
    while True:
        key = name if mode == "name" else (name, version)
        if key in visited:
            reason = "cycle"
            pending = {"name": name, "version": version}
            break
        if len(trace) == budget:
            reason = "budget"
            pending = {"name": name, "version": version}
            break

        if patience is not None and streak >= patience:
            reason = "stalled"
            pending = {"name": name, "version": version}
            break

        record = read_catalog(name, version)
        visited.add(key)
        trace.append({"name": name, "version": version, "record": record})
        if record is None:
            reason = "missing"
            break
        if not valid_record("catalog", name, record):
            reason = "invalid"
            break
        if record["type"] == "table":
            target = {"name": name, "version": version, "table_id": record["table_id"]}
            reason = "found"
            break
        # There is no history fallback or implicit "latest" version here.
        if not nonempty(record.get("next")) or not nonempty(record.get("next_version")):
            reason = "invalid"
            break
        if patience is not None:
            streak = update_streak(edges, streak, name, record["next"])
            trace[-1]["streak"] = streak
        name, version = record["next"], record["next_version"]
    return {
        "calls": len(trace), "reason": reason, "target": target,
        "pending": pending, "trace": trace,
    }


def compare(case_id=None, budget=3):
    results = []
    for key in [case_id] if case_id else CASES:
        catalog = CASES[key]

        def read_catalog(name, version):
            record = catalog.get((name, version))
            return record.copy() if record is not None else None

        row = {"id": key, "start": {"name": START[0], "version": START[1]}}
        for mode in MODES:
            row[mode] = execute(read_catalog, mode, budget)
        results.append(row)
    return {"budget": budget, "results": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASES, help="trace one scenario")
    parser.add_argument("--budget", type=int, choices=range(1, 10), default=3)
    parser.add_argument("--json", action="store_true", help="include all records as JSON")
    args = parser.parse_args()
    result = compare(args.case, args.budget)
    if args.json:
        print(json.dumps(result, indent=2))
        return
    print(f"Read limit per strategy: {args.budget}")
    for row in result["results"]:
        for mode in MODES:
            run = row[mode]
            print(f"{row['id']} {mode}: {run['reason']}, reads={run['calls']}")
            if args.case:
                for step in run["trace"]:
                    print(f"  read_catalog({step['name']}, {step['version']})")
            if run["pending"]:
                step = run["pending"]
                print(f"  Not read: {step['name']} {step['version']}")
            if run["target"]:
                target = run["target"]
                print(f"  Found: {target['name']} {target['version']} ({target['table_id']})")


if __name__ == "__main__":
    main()
