"""Allocate a shared budget for optional second reads. Synthetic, offline exercise."""

import argparse
import json
from fractions import Fraction
from typing import NamedTuple

from experiment import parse, read


class Request(NamedTuple):
    key: str
    fixed: int
    spoiled: int
    loss: int


# Each row represents a different group of ten earlier paired reviews.
def queue(q5_loss):
    return [
        Request("Q1", 4, 3, 12),
        Request("Q2", 3, 0, 3),
        Request("Q3", 7, 0, 2),
        Request("Q4", 7, 1, 3),
        Request("Q5", 6, 2, q5_loss),
    ]


def gain(item):
    return Fraction(item.fixed - item.spoiled, 10)


def avoided_loss(item):
    return gain(item) * item.loss


def allocate(items, budget, tariffs):
    initial = len(items) * tariffs["compact"]
    if budget < initial:
        raise ValueError(f"Need at least {initial} units for the first reads.")
    slots = (budget - initial) // tariffs["large"]

    def top(score):
        # Stable sorting breaks ties in arrival order.
        ranked = sorted(items, key=score, reverse=True)
        return [item for item in ranked if score(item) > 0][:slots]

    return {
        "compact": [],
        "fifo": items[:slots],
        "gain": top(gain),
        "loss": top(lambda item: item.loss),
        "weighted": top(avoided_loss),
    }


def command(raw):
    answer, errors = parse(json.dumps(raw))
    if errors:
        raise ValueError(f"Invalid exercise command: {errors}")
    return answer


def evaluate(items, selected, outcomes):
    chosen = {item.key for item in selected}
    correct = loss = 0
    fixed, spoiled = [], []
    for item in items:
        row = outcomes[item.key]
        expected = command(row["expected"])
        first = command(row["compact"])
        final = first
        if item.key in chosen:
            final = command(row["large"])
            if first != expected and final == expected:
                fixed.append(item.key)
            if first == expected and final != expected:
                spoiled.append(item.key)
        if final == expected:
            correct += 1
        else:
            loss += item.loss
    return correct, loss, fixed, spoiled


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--budget", type=int, default=15)
    parser.add_argument("--q5-loss", type=int, default=10)
    parser.add_argument("--plan", action="store_true", help="Hide all outcomes")
    args = parser.parse_args()
    if args.q5_loss < 0:
        parser.error("Loss must be nonnegative.")
    items = queue(args.q5_loss)
    tariffs = read("cases.json")["tariffs"]
    try:
        plans = allocate(items, args.budget, tariffs)
    except ValueError as exc:
        parser.error(str(exc))

    print(f"budget={args.budget} Q5_loss={args.q5_loss}")
    for name, selected in plans.items():
        cost = len(items) * tariffs["compact"] + len(selected) * tariffs["large"]
        keys = ",".join(item.key for item in selected) or "-"
        forecast = sum(avoided_loss(item) for item in selected)
        change = sum(gain(item) for item in selected)
        print(
            f"{name}: picks={keys} cost={cost} "
            f"expected_gain={float(change):.1f} expected_saved={float(forecast):.1f}"
        )
    if args.plan:
        return

    outcomes = read("queue_outcomes.json")
    for name, selected in plans.items():
        correct, loss, fixed, spoiled = evaluate(items, selected, outcomes)
        print(
            f"{name}: correct={correct}/{len(items)} loss={loss} "
            f"fixed={','.join(fixed) or '-'} spoiled={','.join(spoiled) or '-'}"
        )


if __name__ == "__main__":
    main()
