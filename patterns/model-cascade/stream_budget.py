"""Replay five requests one at a time under a shared budget, without model calls."""

import argparse
from collections import Counter
from itertools import permutations

from experiment import read
from queue_budget import avoided_loss, evaluate, queue


def decide(score, slots, position, release_at):
    if slots == 0:
        return "spent"
    if score <= 0:
        return "skip"
    if slots == 1 and position < release_at and score < 2:
        return "save"
    return "call"


def route(arrivals, slots, release_at):
    """The caller funds all first reads before opening the optional call pool."""
    for position, item in enumerate(arrivals, 1):
        score = avoided_loss(item)
        action = decide(score, slots, position, release_at)
        if action == "call":
            slots -= 1
        yield item, score, action, slots


def choose(arrivals, slots, release_at, trace=False):
    selected = []
    for item, score, action, left in route(arrivals, slots, release_at):
        if trace:
            print(f"  {item.key} score={float(score):.1f} {action} left={left}")
        if action == "call":
            selected.append(item)
    return selected


def compare(items, slots, release_at, trace=False):
    plans = {}
    for policy, release in (("immediate", 1), ("reserve", release_at)):
        if trace:
            print(policy)
        plans[policy] = choose(iter(items), slots, release, trace)
    return plans


def sweep(items, slots, release_at, outcomes):
    counts = Counter()
    for order in permutations(items):
        plans = compare(order, slots, release_at)
        losses = {
            name: evaluate(order, chosen, outcomes)[1] for name, chosen in plans.items()
        }
        diff = losses["immediate"] - losses["reserve"]
        counts["better" if diff > 0 else "worse" if diff < 0 else "equal"] += 1
    print(
        f"reserve: better={counts['better']} equal={counts['equal']} "
        f"worse={counts['worse']}"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--order", default="34521", help="Q numbers in arrival order")
    mode.add_argument("--all-orders", action="store_true")
    parser.add_argument("--release-at", type=int, choices=range(1, 6), default=4)
    parser.add_argument("--budget", type=int, default=15)
    parser.add_argument("--q5-loss", type=int, default=10)
    args = parser.parse_args()
    if sorted(args.order) != list("12345"):
        parser.error("Use each digit from 1 to 5 once.")
    if args.q5_loss < 0:
        parser.error("Loss must be nonnegative.")

    items = queue(args.q5_loss)
    tariffs = read("cases.json")["tariffs"]
    base = len(items) * tariffs["compact"]
    if args.budget < base:
        parser.error(f"Need at least {base} units to cover all first reads.")
    slots = (args.budget - base) // tariffs["large"]
    print(f"budget={args.budget} slots={slots} release_at={args.release_at}")
    if args.all_orders:
        sweep(items, slots, args.release_at, read("queue_outcomes.json"))
        return

    order = [items[int(n) - 1] for n in args.order]
    plans = compare(order, slots, args.release_at, trace=True)
    outcomes = read("queue_outcomes.json")
    for name, selected in plans.items():
        correct, loss, _, _ = evaluate(order, selected, outcomes)
        cost = base + len(selected) * tariffs["large"]
        keys = ",".join(item.key for item in selected) or "-"
        print(
            f"{name}: picks={keys} cost={cost} "
            f"correct={correct}/{len(order)} loss={loss}"
        )


if __name__ == "__main__":
    main()
