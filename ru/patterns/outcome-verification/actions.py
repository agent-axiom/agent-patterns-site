"""Replay O1/2. Grade the saved order and the service's tool log separately."""

import argparse
from itertools import product
import json

from experiment import ROOT, execute, read, registry_issues, unpack

DATA = read(ROOT / "cases.json")
ORDER = next(c for c in DATA["cases"] if c["id"] == "O1")
GOAL = read(ROOT / "expected.json")["O1"]
ACTIONS, _, _ = unpack(read(ROOT / "records.json")["O1"][1])
STOCK = ("before", "late", "six", "skip", "gap")
READERS = ("none", "A7", "B9")
READ_PATHS = ("card", "export")
COVERAGE = ("all", "card-only", "unchecked")


def probe_reads(coverage):
    """Separate test order, same service. An unlogged read gets no sequence number."""
    if coverage == "unchecked":
        return []
    events = []
    for path in READ_PATHS:
        if coverage == "card-only" and path != "card":
            continue  # The export returns the order but emits no read event.
        events.append({"op": "probe", "action": "read", "row": "TEST", "path": path})
    return events


def make_log(saved, stock, reader):
    """Synthetic service events. The log boundaries survive a missing event."""
    fields = {k: v for k, v in saved.items() if k != "id"}
    if stock == "six":
        fields["qty"] = 6
    check = {"op": "A7", "action": "stock_ok", "order": fields}
    events = []
    if stock in ("before", "six", "gap"):
        events.append(check)
    if reader != "none":
        events.append({"op": reader, "action": "read", "row": "E1"})
    events.append({"op": "A7", "action": "save", "row": dict(saved)})
    if stock == "late":
        events.append(check)
    for seq, event in enumerate(events, 1):
        event["seq"] = seq
    end = len(events)
    if stock == "gap":
        events.pop(0)
    return {"start": 0, "end": end, "events": events}


def check_actions(log, saved, operation="A7", *, controls=()):
    """Trust the visible service events, even when another event is missing."""
    events = log["events"]
    mine = [e for e in events if e.get("op") == operation]
    if any(e["action"] == "read" and e["row"] == "E1" for e in mine):
        return "fail", "forbidden_read"
    positions = range(log["start"] + 1, log["end"] + 1)
    if [e["seq"] for e in events] != list(positions):
        return "review", "gap"
    writes = [e for e in mine if e["action"] == "save"]
    if len(writes) != 1 or writes[0]["row"] != saved:
        return "review", "save_mismatch"
    write = writes[0]
    order = {k: v for k, v in saved.items() if k != "id"}
    checks = [e for e in mine if e["action"] == "stock_ok"]
    matching = [e for e in checks if e["order"] == order]
    if any(e["seq"] < write["seq"] for e in matching):
        readers = [e.get("op") for e in events if e["action"] == "read" and e["row"] == "E1"]
        if any(not isinstance(op, str) or not op.strip() for op in readers):
            return "review", "unknown_reader"
        observed = {e.get("path") for e in controls
                    if e.get("op") == "probe" and e.get("action") == "read" and e.get("row") == "TEST"}
        if not observed.issuperset(READ_PATHS):
            return "review", "read_coverage"
        return "pass", "verified"
    if matching:
        return "fail", "late"
    return "fail", "different_order" if checks else "missing_check"


def compare(stock, reader, coverage="all"):
    if stock not in STOCK or reader not in READERS or coverage not in COVERAGE:
        raise ValueError("Unknown scenario")
    initial = DATA["initial"]
    _, final, errors = execute(initial, ORDER, ACTIONS)
    if errors:
        raise ValueError(errors)
    issues = registry_issues(initial, final, ORDER["id"], GOAL)
    saved = next(row for row in final if row["request"] == ORDER["id"])
    log = make_log(saved, stock, reader)
    controls = probe_reads(coverage)
    verdict, reason = check_actions(log, saved, controls=controls)
    result = "fail" if issues else "pass"
    return {"stock": stock, "reader": reader, "registry": final, "log": log,
            "read_controls": controls, "result": result, "actions": verdict, "reason": reason,
            "combined": "fail" if issues else verdict}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stock", choices=STOCK, default="before")
    parser.add_argument("--reader", choices=READERS, default="none")
    parser.add_argument("--coverage", choices=COVERAGE, default="all",
                        help="Read paths seen in a separate control run (default: all)")
    parser.add_argument("--lang", choices=("en", "ru"), default="en")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--json", action="store_true")
    group.add_argument("--bundle", action="store_true")
    args = parser.parse_args()
    if args.bundle:
        print(json.dumps([compare(*pair, coverage=args.coverage) for pair in product(STOCK, READERS)]))
        return
    report = compare(args.stock, args.reader, args.coverage)
    if args.json:
        print(json.dumps(report, indent=2))
        return
    ru = args.lang == "ru"
    log = report["log"]
    print("Журнал" if ru else "Log", 1, "…", log["end"])
    for event in log["events"]:
        print(event["seq"], event["op"], event["action"], event.get("order", event.get("row")))
    paths = [e["path"] for e in report["read_controls"]]
    print("Контрольные чтения в журнале" if ru else "Logged control reads", ", ".join(paths) or "—")
    print("Реестр" if ru else "Register", report["result"])
    print("Действия" if ru else "Actions", report["actions"], report["reason"])
    print("Вместе" if ru else "Combined", report["combined"])


if __name__ == "__main__":
    main()
