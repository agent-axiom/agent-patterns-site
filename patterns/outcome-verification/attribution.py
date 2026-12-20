"""O1/2: compare the snapshot verdict with the assistant's committed writes."""

import argparse
from copy import deepcopy
import json

from experiment import OLD_DATE, ROOT, compare, read, registry_issues, valid_qty


def replay(log, initial, final):
    """Check a contiguous interval in the example's insert/update journal."""
    state = {row["id"]: row for row in initial}
    end_state = {row["id"]: row for row in final}
    if not log.get("operation"):
        return False
    if len(state) != len(initial) or len(end_state) != len(final):
        return False
    cursor = log["start"]
    for event in log["events"]:
        cursor += 1
        if event["seq"] != cursor or not event.get("op"):
            return False
        row = event["after"]
        if not valid_qty(row["qty"]) or state.get(row["id"]) != event["before"]:
            return False
        state[row["id"]] = row
    return cursor == log["end"] and state == end_state


def check_operation(log, initial, final, goal, request="O1"):
    if not replay(log, initial, final):
        return "review"
    mine = [e for e in log["events"]
            if e["op"] == log["operation"]]
    if len(mine) != 1 or mine[0]["before"] is not None:
        return "fail"
    saved = mine[0]["after"]
    if registry_issues(initial, [*initial, saved], request, goal):
        return "fail"
    orders = [row for row in final if row["request"] == request]
    return "pass" if orders == [saved] else "fail"


def compare_logs():
    data = read(ROOT / "cases.json")
    goals = read(ROOT / "expected.json")
    records = read(ROOT / "records.json")
    run = compare(data, goals, records, case_id="O1", attempt=2, control=OLD_DATE)["detail"]
    journal = read(ROOT / "journal.json")
    results = []
    for scenario in ("staff", "assistant", "gap"):
        log = deepcopy(journal)
        if scenario == "assistant":
            log["events"][-1]["op"] = log["operation"]
        elif scenario == "gap":
            log["events"].pop()
        results.append({
            "scenario": scenario,
            "log": log,
            "snapshot": "pass" if run["passed"] else "fail",
            "operation": check_operation(log, data["initial"], run["registry"], goals["O1"]),
        })
    return {"initial": data["initial"], "final": run["registry"], "results": results}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="include snapshots and events")
    report = compare_logs()
    if parser.parse_args().json:
        print(json.dumps(report, indent=2))
    else:
        for result in report["results"]:
            events = " ".join(f"{e['seq']}={e['op']}" for e in result["log"]["events"])
            print(f"{result['scenario']:<10} {events:<13} "
                  f"snapshot={result['snapshot']}  operation={result['operation']}")
