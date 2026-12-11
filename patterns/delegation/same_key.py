"""Replay a correction with the same or a new key. No messages are sent."""

import argparse
import json
from copy import deepcopy

import delivery_status
from experiment import ROOT

RETENTION_MINUTES = 10
POLICIES = ("same_key", "new_key")
CASES = {"K1": {"accepted": True}, "K2": {"accepted": False}}


class Provider:
    """In this simulation each new acceptance delivers exactly one copy."""

    def __init__(self):
        self.records = {}
        self.copies = 0

    def submit(self, recipient, key, payload, now):
        slot = (recipient, key)
        record = self.records.get(slot)
        if record and now < record["expires_at"]:
            if record["payload"] != payload:
                raise ValueError("An active key cannot be reused for a different payload")
            return "replayed", record["delivery_id"]

        self.copies += 1
        delivery_id = f"D{self.copies}"
        self.records[slot] = {
            "payload": deepcopy(payload),
            "delivery_id": delivery_id,
            "expires_at": now + RETENTION_MINUTES,
        }
        return "accepted", delivery_id


def replay(message, policy, first_accepted, minutes):
    provider = Provider()
    recipient = message["recipient"]
    correction_id = message["correction_id"]
    payload = message["correction"]
    key = f"{correction_id}:{recipient}"
    retry_key = key if policy == "same_key" else f"{key}:retry"

    # Only the simulator knows whether the first submission reached the provider.
    original_id = None
    if first_accepted:
        _, original_id = provider.submit(recipient, key, payload, now=0)

    first = {"correction_id": correction_id, "attempt_id": "C-1", "key": key}
    retry = {"correction_id": correction_id, "attempt_id": "C-2", "key": retry_key}
    trace = [
        {"event": "initial", **first, "at": 0, "status": "unknown"},
        {"event": "lookup", **first, "at": minutes, "status": "unknown"},
        {"event": "resend", **retry, "at": minutes},
    ]
    outcome, delivery_id = provider.submit(recipient, retry_key, payload, now=minutes)
    trace.append({
        "event": "receipt", **retry, "at": minutes, "status": "delivered",
        "outcome": outcome, "delivery_id": delivery_id,
    })
    return {
        "attempts": 2, "lookups": 1, "trace": trace,
        "measurement": {
            "original_delivered": original_id is not None, "original_delivery_id": original_id,
            "copies": provider.copies, "duplicates": max(0, provider.copies - 1),
        },
    }


def compare(data, cases, minutes):
    # Reuse the R2 correction and its identity without replaying the U scenarios.
    result = delivery_status.compare(data, cases=(), policies=())
    result["minutes"] = minutes
    result["retention_minutes"] = RETENTION_MINUTES
    for key in cases:
        row = {"id": key}
        for policy in POLICIES:
            row[policy] = replay(result, policy, CASES[key]["accepted"], minutes)
        result["results"].append(row)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASES, help="run one scenario")
    parser.add_argument("--minutes", type=int, default=5, help="virtual minutes before retry")
    parser.add_argument("--json", action="store_true", help="include the full traces as JSON")
    args = parser.parse_args()
    if args.minutes < 0:
        parser.error("--minutes must be nonnegative")
    data = json.loads((ROOT / "data.json").read_text(encoding="utf-8"))
    result = compare(data, [args.case] if args.case else CASES, args.minutes)
    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return
    print(f"Correction {result['correction_id']}. Reader C. First receipt and lookup: unknown.")
    print(f"Retry at t={args.minutes} min. Key retention: {RETENTION_MINUTES} min.")
    for row in result["results"]:
        for policy in POLICIES:
            path = row[policy]
            receipt = path["trace"][-1]
            measured = path["measurement"]
            print(
                f"{row['id']} {policy}: {receipt['outcome']} {receipt['delivery_id']}, "
                f"copies={measured['copies']}, duplicates={measured['duplicates']}"
            )


if __name__ == "__main__":
    main()
