"""Correct an already registered T1. Run offline with python3 history.py."""

import argparse
from copy import deepcopy
import json

from experiment import ROOT, Meter, read, run, same_content
from revision import CHANGES, EXTRA, channel_lines, prepare


def current(rows):
    """One request, one chain. Follow receipts rather than storage order."""
    index = {row["id"]: row for row in rows}
    replaced = {row["replaces"] for row in rows
                if row["replaces"] is not None}
    heads = index.keys() - replaced
    if len(index) != len(rows) or len(heads) != 1:
        raise ValueError("Expected one current version and distinct receipts")
    head = index[next(iter(heads))]
    cursor = head["id"]
    while cursor is not None:
        if cursor not in index:
            raise ValueError("Broken chain")
        cursor = index.pop(cursor)["replaces"]
    if index:
        raise ValueError("Unreachable history")
    return head


def publish(rows, mode, base, report, approval):
    # A single writer in this exercise. Check before either kind of write.
    if len(rows) != 1 or not same_content(current(rows), base):
        raise ValueError("The current version changed")
    if (not approval or approval["request"] != base["request"]
            or approval["base"] != base["id"]
            or not same_content(approval["report"], report)):
        raise ValueError("Approval does not cover this correction")
    entry = deepcopy({"request": base["request"], "report": report, "approval": approval})
    if mode == "overwrite":
        rows[0] = dict(entry, id=base["id"], replaces=None)
    elif mode == "version":
        rows.append(dict(entry, id="R2", replaces=base["id"]))
    else:
        raise ValueError("Unknown strategy")


def registered_t1():
    case = next(c for c in read(ROOT / "test.json")["cases"] if c["id"] == "T1")
    first = run(case, read(ROOT / "records-test.json"), read(ROOT / "policy.json")["selected"], 9)
    [original] = first["registry"]
    # Add fictional shift supervisor IDs to the role in the original exercise.
    original["replaces"] = None
    original["approval"].update(id="A1", supervisor="S1", base=None)
    return original, first["spent"]


def compare(change="market", decision="approve"):
    if change not in ("market", "same") or decision not in ("approve", "refuse"):
        raise ValueError("Unknown amendment or decision")
    original, spent = registered_t1()
    period, site, market = CHANGES[change]
    docs = {market: dict(EXTRA[market], id=market)}
    results = []
    for mode in ("overwrite", "version"):
        rows = [deepcopy(original)]
        meter = Meter(9)
        meter.spent = spent
        report = prepare(meter, docs, period, [site, market], original["report"])

        def review():
            if decision == "approve":
                return {"id": "A2", "base": original["id"], "request": original["request"],
                        "reviewer": original["approval"]["reviewer"], "supervisor": "S2",
                        "report": deepcopy(report)}
            return None

        approval = meter.call("review", review, lambda _: decision)
        if approval:
            # Both writes cost the same unit under the chapter's tariff.
            meter.call("append", lambda: publish(rows, mode, original, report, approval),
                       lambda _: mode)
        active = current(rows)
        receipt = next(row for row in rows if row["id"] == original["id"])
        results.append({"mode": mode, "spent": meter.spent, "registry": rows,
                        "proposal": report, "decision": decision, "current": active["id"],
                        "original_intact": same_content(receipt, original),
                        "correction_applied": bool(approval)
                        and same_content(active["approval"], approval)
                        and same_content(active["report"], report)})
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--change", choices=("market", "same"), default="market")
    parser.add_argument("--decision", choices=("approve", "refuse"), default="approve")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--bundle", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.bundle:
        print(json.dumps({f"{change}/{decision}": compare(change, decision)
                          for change in ("market", "same") for decision in ("approve", "refuse")}))
    else:
        runs = compare(args.change, args.decision)
        if args.json:
            print(json.dumps(runs, indent=2, ensure_ascii=False))
        else:
            for result in runs:
                print(result["mode"], "·", result["spent"], "/ 9 ·", result["decision"])
                for row in result["registry"]:
                    a = row["approval"]
                    print(" ", row["id"], "replaces", row["replaces"] or "-", "·",
                          a["id"], a["supervisor"], "·", row["report"]["total"],
                          "·", channel_lines(row["report"])["market"]["source"])
                for key in ("current", "original_intact", "correction_applied"):
                    print(" ", key, result[key])
