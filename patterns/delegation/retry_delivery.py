"""Replay one correction retry on a channel without deduplication."""

import argparse
import json

import digest_correction
from experiment import ROOT

POLICIES = ("all", "failed_only")
# Count deliveries only. Both recorded open states imply successful delivery.
OUTCOMES = {"opened": "delivered", "delivered_unread": "delivered", "failed": "failed"}


def replay(first_round, policy, still_fails):
    trace = first_round.copy()
    for event in first_round:
        if policy == "failed_only" and event["outcome"] != "failed":
            continue
        failed = still_fails and event["recipient"] == "C"
        trace.append({**event, "round": 2, "outcome": "failed" if failed else "delivered"})

    copies = {event["recipient"]: 0 for event in first_round}
    for event in trace:
        if event["outcome"] == "delivered":
            copies[event["recipient"]] += 1
    return {
        "retry_attempts": len(trace) - len(first_round),
        "attempts": len(trace),
        "deliveries": sum(copies.values()),
        "coverage": {
            "delivered": sum(count > 0 for count in copies.values()),
            "total": len(copies),
        },
        "duplicates": sum(max(0, count - 1) for count in copies.values()),
        "copies": copies,
        "trace": trace,
    }


def compare(data, policies, still_fails=False):
    initial = digest_correction.compare(data, ("explicit",))
    correction = initial["explicit"]["correction"]
    correction_id = ":".join([
        initial["case"], correction["from_version"], correction["to_version"], correction["target"],
    ])
    first_round = []
    for reader in initial["audience"]:
        notice = initial["explicit"]["readers"][reader]["notice"]
        first_round.append({
            "round": 1, "recipient": reader, "correction_id": correction_id,
            "outcome": OUTCOMES[notice],
        })
    result = {
        "case": initial["case"], "reads": initial["reads"], "audience": initial["audience"],
        "correction_id": correction_id, "correction": correction, "still_fails": still_fails,
    }
    for policy in policies:
        result[policy] = replay(first_round, policy, still_fails)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--policy", choices=POLICIES, help="run only one policy")
    parser.add_argument("--still-fails", action="store_true", help="C's second attempt fails too")
    parser.add_argument("--json", action="store_true", help="include payload and traces as JSON")
    args = parser.parse_args()
    data = json.loads((ROOT / "data.json").read_text(encoding="utf-8"))
    policies = [args.policy] if args.policy else POLICIES
    result = compare(data, policies, args.still_fails)
    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return
    print(f"Correction {result['correction_id']}. Journal reads: {result['reads']}.")
    for policy in policies:
        row = result[policy]
        coverage = row["coverage"]
        print(
            f"{policy}: retries={row['retry_attempts']}, attempts={row['attempts']}, "
            f"deliveries={row['deliveries']}, coverage={coverage['delivered']}/{coverage['total']}, "
            f"duplicates={row['duplicates']}"
        )
        for reader, count in row["copies"].items():
            steps = [
                f"{event['round']}:{event['outcome']}"
                for event in row["trace"] if event["recipient"] == reader
            ]
            print(f"  {reader}: {', '.join(steps)}; copies={count}")


if __name__ == "__main__":
    main()
