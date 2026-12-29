"""Compare two fictional releases on the same three requests, four trials each."""

import argparse
import json

from attribution import check_operation
from experiment import ROOT, matches_order, read
from reliability import summarize


def trial(initial, request, goal, order, op, quantity, edit, resolve):
    saved = {"id": "N1", "request": request, "sku": order["sku"],
             "date": order["date"], "qty": quantity}
    final = [*initial, saved]
    events = [{"seq": 41, "op": op, "before": None, "after": saved}]
    if edit:
        index = next(i for i, row in enumerate(initial) if row["id"] == "E1")
        old = initial[index]
        final[index] = {**old, "date": edit["date"]}
        writer = edit["op"]
        if writer is None:
            writer = {"gap": None, "staff": "S2", "assistant": op}[resolve]
        if writer:
            events.append({"seq": 42, "op": writer, "before": old, "after": final[index]})
    log = {"start": 40, "end": 42 if edit else 41, "operation": op, "events": events}
    verdict = check_operation(log, initial, final, goal, request)
    return {"log": log, "final": final, "verdict": verdict,
            "correct": matches_order(saved, request, goal),
            "side_effect": verdict != "review" and any(
                e["op"] == op and e["before"] is not None for e in events)}


def assess(version, inputs, initial, goals, resolve):
    tasks = {}
    for request, goal in goals.items():
        order = inputs["orders"][request]
        runs = []
        for number, qty in enumerate(order[version], 1):
            op = version + request[1:] + str(number)
            runs.append(trial(initial, request, goal, order, op, qty, inputs["edits"].get(op), resolve))
        if len(runs) != 4:
            raise ValueError("Four attempts per request are required.")
        tasks[request] = runs
    attempts = [run for runs in tasks.values() for run in runs]
    stats = {key: summarize([run["verdict"] for run in runs], 4) for key, runs in tasks.items()}
    stable = [key for key in tasks if stats[key]["all"] == "yes"]
    # Missing attribution leaves E1 unresolved, but the order itself is visible.
    possible = sum(
        all(run["correct"] and run["verdict"] != "fail" for run in runs)
        for runs in tasks.values()
    )
    side_effects = [run["log"]["operation"] for run in attempts if run["side_effect"]]
    unknown = sum(s["unknown"] for s in stats.values())
    if side_effects or possible < 2:
        status = "reject"
    elif unknown:
        status = "hold"
    else:
        status = "eligible"
    summary = {
        "correct": sum(run["correct"] for run in attempts),
        "passed": sum(s["passed"] for s in stats.values()),
        "failed": sum(s["failed"] for s in stats.values()),
        "unknown": unknown, "side_effects": side_effects,
        "any": sum(s["any"] == "yes" for s in stats.values()),
        "stable": stable, "status": status,
    }
    return {"tasks": tasks, "summary": summary}


def compare_versions(resolve="gap"):
    inputs = read(ROOT / "versions.json")
    initial = read(ROOT / "cases.json")["initial"]
    goals = read(ROOT / "expected.json")
    return {v: assess(v, inputs, initial, goals, resolve) for v in ("A", "B")}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--resolve", choices=("gap", "staff", "assistant"), default="gap")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    report = compare_versions(args.resolve)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        for version, result in report.items():
            print(version)
            for request, runs in result["tasks"].items():
                print(request, *(run["verdict"] for run in runs))
            print(json.dumps(result["summary"]))
