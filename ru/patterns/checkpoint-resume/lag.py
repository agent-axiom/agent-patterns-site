"""R7–R10. What should the worker do after an empty journal lookup?"""

import argparse
import json
from copy import deepcopy

from experiment import DEFAULT_DATA, Catalog, lookup, recovery_action

CHECKS = (0, 2, 5)  # Seconds since restart. No wall-clock sleeps.


def decide(policy, status):
    if policy == "immediate" and status == "unknown":
        return "retry"
    return recovery_action("reconcile", status)


def recover(intent, policy, lag, first=False):
    catalog = Catalog()
    local = {"intent": deepcopy(intent), "attempt": "A1", "phase": "pending", "receipt": None}
    catalog.apply(local["intent"], local["attempt"])  # The crash loses the reply.
    reads = []
    schedule = CHECKS[:1] if first else CHECKS
    for second in schedule:
        # The simulator controls visibility. The worker sees only lookup's result.
        if second >= lag:
            catalog.publish()
        attempt = local["attempt"]
        status, receipt = lookup(catalog.journal, local["intent"], attempt)
        action = decide(policy, status)
        reads.append(
            dict(
                at_s=second,
                attempt=attempt,
                status=status,
                receipt=receipt,
                action=action,
            )
        )
        if action == "wait":
            continue
        if action == "review":
            local["phase"] = "review"
            break
        if action == "retry":
            # This experiment allows at most one extra write. Its reply arrives.
            local["attempt"] = "A2"
            receipt = catalog.apply(local["intent"], local["attempt"])
        local.update(phase="done", receipt=receipt)
        break

    # Only the evaluator can inspect the full revision history.
    rows = [
        row
        for row in catalog.rows
        if row["operation"] == intent["operation"]
        and row["payload"] == intent["payload"]
    ]
    return {
        "reads": reads,
        "checkpoint": local,
        "history": rows,
        "duplicates": max(0, len(rows) - 1),
    }


def compare(lag=2, first=False):
    if lag < 0:
        raise ValueError("lag must be nonnegative")
    intent = json.loads(DEFAULT_DATA.read_text(encoding="utf-8"))["intent"]
    return {p: recover(intent, p, lag, first) for p in ("immediate", "recheck")}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--lag", type=int, default=2, help="A1 visible N seconds after restart"
    )
    parser.add_argument(
        "--first", action="store_true", help="Stop after the first decision"
    )
    parser.add_argument("--lang", choices=("en", "ru"), default="en")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    if args.lag < 0:
        parser.error("--lag must be nonnegative")
    runs = compare(args.lag, args.first)
    if args.json:
        print(json.dumps(runs, indent=2, ensure_ascii=False))
        return
    ru = args.lang == "ru"
    for policy, result in runs.items():
        print(policy)
        for read in result["reads"]:
            print(
                f"  +{read['at_s']}s {read['attempt']} · {read['status']} "
                f"{read['receipt'] or '—'} → {read['action']}"
            )
        local = result["checkpoint"]
        print(
            "  " + ("Контрольная точка" if ru else "Checkpoint"),
            local["attempt"],
            local["phase"],
            local["receipt"] or "—",
        )
        print(
            "  " + ("История" if ru else "History"),
            ", ".join(row["row"] for row in result["history"]),
            "·",
            "дублей" if ru else "duplicates",
            result["duplicates"],
        )


if __name__ == "__main__":
    main()
