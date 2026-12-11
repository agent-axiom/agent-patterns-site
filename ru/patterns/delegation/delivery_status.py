"""Replay a missing delivery receipt for reader C. No messages are sent."""

import argparse
import json

import digest_correction
from experiment import ROOT

POLICIES = ("immediate", "reconcile")
# Only the evaluator sees the actual first delivery. A lookup can be inconclusive.
CASES = {
    "U1": {"original_delivered": True, "lookup": "delivered"},
    "U2": {"original_delivered": False, "lookup": "failed"},
    "U3": {"original_delivered": True, "lookup": "unknown"},
    "U4": {"original_delivered": False, "lookup": "unknown"},
}


def replay(policy, correction_id, lookup):
    original = {"correction_id": correction_id, "attempt_id": "C-1"}
    status = "unknown"
    trace = [{"event": "initial", **original, "status": status}]
    lookups = 0
    decision = "resend"
    if policy == "reconcile":
        status = lookup(original["attempt_id"])
        lookups += 1
        trace.append({"event": "lookup", **original, "status": status})
        # "failed" means a terminal failure with no delivery, not a timeout.
        if status == "delivered":
            decision = "skip"
        elif status == "failed":
            decision = "resend"
        else:
            decision = "hold"
    trace.append({"event": "decision", **original, "decision": decision})

    retries = 0
    if decision == "resend":
        retry = {"correction_id": correction_id, "attempt_id": "C-2"}
        retries += 1
        trace.append({"event": "resend", **retry})
        # In this replay each retry delivers a separate copy and gets a receipt.
        status = "delivered"
        trace.append({"event": "receipt", **retry, "status": status})
    return {
        "lookups": lookups, "retries": retries, "decision": decision,
        "status": status, "trace": trace,
    }


def compare(data, cases, policies):
    # Reuse the correction, not the previous exercise's delivery outcome for C.
    initial = digest_correction.compare(data, ("explicit",))
    correction = initial["explicit"]["correction"]
    correction_id = ":".join([
        initial["case"], correction["from_version"], correction["to_version"], correction["target"],
    ])
    results = []
    for key in cases:
        row = {"id": key}
        receipts = {"C-1": CASES[key]["lookup"]}
        for policy in policies:
            path = replay(policy, correction_id, receipts.get)
            delivered = CASES[key]["original_delivered"]
            copies = int(delivered) + path["retries"]
            path["measurement"] = {
                "original_delivered": delivered, "copies": copies,
                "duplicates": max(0, copies - 1),
            }
            row[policy] = path
        results.append(row)
    return {
        "case": initial["case"], "reads": initial["reads"], "recipient": "C",
        "correction_id": correction_id, "correction": correction, "results": results,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASES, help="run one receipt scenario")
    parser.add_argument("--policy", choices=POLICIES, help="run only one policy")
    parser.add_argument("--json", action="store_true", help="include the full traces as JSON")
    args = parser.parse_args()
    data = json.loads((ROOT / "data.json").read_text(encoding="utf-8"))
    policies = [args.policy] if args.policy else POLICIES
    result = compare(data, [args.case] if args.case else CASES, policies)
    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return
    print(f"Correction {result['correction_id']}. Reader C. Initial receipt: unknown.")
    for row in result["results"]:
        for policy in policies:
            path = row[policy]
            measured = path["measurement"]
            print(
                f"{row['id']} {policy}: {path['decision']}, status={path['status']}, "
                f"lookups={path['lookups']}, retries={path['retries']} | "
                f"measured copies={measured['copies']}, duplicates={measured['duplicates']}"
            )


if __name__ == "__main__":
    main()
