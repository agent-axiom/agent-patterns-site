"""Replay T3 with a timed-out escalation. No model calls or real charges."""

import argparse
from itertools import product
import json

from experiment import gate_errors, parse, read

DATA = read("cases.json")
LETTER = next(c for c in DATA["cases"] if c["id"] == "T3")
RECORDS = read("records.json")
GATE = read("policy.json")["gate"]
RATES = DATA["tariffs"]
BILLING = ("charged", "pending", "free")
OUTCOMES = ("reply", "timeout")
LIMITS = (6, 10, 11)


def run(budget, billing, guarded, call):
    """Both policies use the same gate and allow at most one retry."""
    if billing not in BILLING:
        raise ValueError("Unknown billing status")
    spent = held = 0
    events = []
    remaining = None

    def finish(reason, command=None):
        return {
            "before_retry": remaining,
            "reason": reason, "events": events, "output": command,
            "spent": spent, "held": held, "remaining": budget - spent - held,
            "overrun": max(0, spent - budget),
            "max_overrun": max(0, spent + held - budget),
        }

    if budget < RATES["compact"]:
        return finish("budget_initial")
    spent += RATES["compact"]
    answer, errors = parse(call("compact"))
    events.append("compact_reply")
    if not gate_errors(answer, errors, LETTER["text"], GATE):
        return finish("accepted", answer)

    price = RATES["large"]
    if spent + price > budget:
        return finish("budget_fallback")
    try:
        raw = call("large")
    except TimeoutError:
        events.append("large_timeout")
        if billing == "charged":
            spent += price
        elif billing == "pending":
            held += price
        # Only a confirmed zero charge releases all five units.
        remaining = budget - spent - held
        if guarded and remaining < price:
            return finish("wait" if held else "stop")

        spent += price  # In this exercise the retry always incurs the full fee.
        try:
            raw = call("large")
        except TimeoutError:
            events.append("retry_timeout")
            return finish("retry_timeout")
        events.append("retry_reply")
    else:
        spent += price
        events.append("large_reply")
    output, errors = parse(raw)
    return finish("invalid" if errors else "ready", output)


def compare(budget, billing, retry):
    if type(budget) is not int or budget < 0 or retry not in OUTCOMES:
        raise ValueError("Invalid simulation parameters")
    report = {"budget": budget, "billing": billing, "retry": retry}
    for mode in ("automatic", "guarded"):
        attempts = iter(("timeout", retry))

        def replay(model):
            if model == "large" and next(attempts) == "timeout":
                raise TimeoutError
            return RECORDS[model][LETTER["id"]]

        report[mode] = run(budget, billing, mode == "guarded", replay)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--budget", type=int, default=6)
    parser.add_argument("--billing", choices=BILLING, default="charged")
    parser.add_argument("--retry", choices=OUTCOMES, default="reply")
    parser.add_argument("--lang", choices=("en", "ru"), default="en")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--bundle", action="store_true")
    group.add_argument("--json", action="store_true")
    args = parser.parse_args()
    if args.budget < 0:
        parser.error("Budget must be nonnegative.")
    if args.bundle:
        print(json.dumps([compare(*row) for row in product(LIMITS, BILLING, OUTCOMES)]))
        return
    report = compare(args.budget, args.billing, args.retry)
    if args.json:
        print(json.dumps(report, indent=2))
        return
    ru = args.lang == "ru"
    print("T3", args.budget, args.billing, args.retry)
    print("Правило | Вызовы | Решение | Команда | Списано | Резерв | Перерасход (мин…макс)"
          if ru else "Policy | Calls | Decision | Command | Spent | Held | Overrun (min…max)")
    for mode in ("automatic", "guarded"):
        row = report[mode]
        out = row["output"]
        command = f"{out['action']} {out['qty']}" if out else "—"
        print(mode, len(row["events"]), row["reason"], command, row["spent"], row["held"],
              f"{row['overrun']}…{row['max_overrun']}", sep=" | ")


if __name__ == "__main__":
    main()
