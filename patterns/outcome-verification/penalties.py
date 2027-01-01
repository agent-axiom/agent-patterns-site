"""Chapters 16–17. Replay recorded subtitle decisions without contacting any service."""

import argparse
from collections import defaultdict
from fractions import Fraction
import json

ORDER = "AVJK"
PRICE = {"first": 1, "second": 1, "third": 1, "counter": 2}

# Film, weight, reference frame, three proposed frames, independent frame count.
CASES = {
    "D1": {"budget": 2, "rows": [["L", 9, 2, 2, 2, 2, None], ["S", 1, 2, 3, 2, 2, 2]]},
    "D2": {"budget": 3, "rows": [["Y", 2, 2, 3, 2, 1, 1], ["Y", 1, 2, 3, 2, 2, 2]]},
    "D3": {"budget": 2, "rows": [["L", 9, 2, 2, 2, 2, None], ["S", 1, 2, 3, 3, 2, 2]]},
}


def decide(name, proposals):
    """Read just the selected responses. Neither the film nor the reference is available."""
    actions = []

    def ask(source):
        actions.append(source)  # Even an unavailable counter costs two units.
        return proposals[source]

    if name == "A":
        answer = ask("first")
    elif name == "V":
        a, b, c = ask("first"), ask("second"), ask("third")
        if a == b or a == c:
            answer = a
        elif b == c:
            answer = b
        else:
            answer = None
    elif name == "J":
        a, b = ask("first"), ask("second")
        answer = a if a == b else ask("counter")
    elif name == "K":
        answer = ask("counter")
    else:
        raise ValueError("Unknown strategy")
    return answer, actions


def evaluate(case, name):
    """Score a simulated path even if it would exceed the cap. Never execute paid calls."""
    trace = []
    films = defaultdict(lambda: [0, 0])
    total = spend = 0
    for film, weight, reference, a, b, c, counter in case["rows"]:
        answer, actions = decide(name, {"first": a, "second": b, "third": c, "counter": counter})
        cost = sum(PRICE[source] for source in actions)
        penalty = 2 if answer is None else 0 if answer == reference else 6
        trace.append(dict(film=film, weight=weight, answer=answer, actions=actions,
                          cost=cost, penalty=penalty))
        films[film][0] += weight * penalty
        films[film][1] += weight
        total += weight * penalty
        spend += weight * cost
    peak = max(row["cost"] for row in trace)
    worst = max(Fraction(loss, weight) for loss, weight in films.values())
    return dict(allowed=peak <= case["budget"], peak=peak, total=total, worst=worst,
                spend=spend, films=dict(films), trace=trace)


def winner(scores, criterion):
    if criterion not in ("total", "worst"):
        raise ValueError("Expected total or worst")
    eligible = [name for name in ORDER if scores[name]["allowed"]]
    # min keeps the first rule in A, V, J, K order on an exact tie.
    return min(eligible, key=lambda name: (scores[name][criterion], scores[name]["spend"]))


def choose(case, criterion="worst"):
    """Return the chosen rule, its weighted total penalty and its weighted spend."""
    scores = {name: evaluate(case, name) for name in ORDER}
    name = winner(scores, criterion)
    return [name, scores[name]["total"], scores[name]["spend"]]


def compare(label, budget):
    case = dict(CASES[label], budget=budget)
    scores = {name: evaluate(case, name) for name in ORDER}
    return dict(case=label, budget=budget, scores=scores,
                winners={key: winner(scores, key) for key in ("total", "worst")})


def bundle():
    return {
        "cases": [dict(id=label, **case) for label, case in CASES.items()],
        "runs": [compare(label, cap) for label in CASES for cap in range(1, 5)],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASES, default="D1")
    parser.add_argument("--budget", type=int, choices=range(1, 5), help="Limit per episode")
    parser.add_argument("--lang", choices=("ru", "en"), default="en")
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--json", action="store_true", help="Include all actions and film totals")
    output.add_argument("--bundle", action="store_true", help="Export the offline browser cases")
    args = parser.parse_args()
    cap = args.budget or CASES[args.case]["budget"]
    result = compare(args.case, cap)
    if args.json or args.bundle:
        # Fractions are serialized only after the winners are known.
        print(json.dumps(bundle() if args.bundle else result, default=str, indent=2 if args.json else None))
        return
    ru = args.lang == "ru"
    print(args.case, "Лимит на эпизод" if ru else "Per-episode cap", cap)
    print("Правило | Расход по эпизодам | Допуск | Сумма штрафов | Худшее среднее | Расход с весами"
          if ru else "Rule | Episode costs | Eligible | Total penalty | Worst mean | Weighted spend")
    for name, score in result["scores"].items():
        costs = ", ".join(str(row["cost"]) for row in score["trace"])
        allowed = ("нет", "да") if ru else ("no", "yes")
        print(name, costs, allowed[score["allowed"]], score["total"], score["worst"],
              score["spend"], sep=" | ")
    print("По сумме штрафов" if ru else "Lowest total penalty", result["winners"]["total"])
    print("По худшему среднему" if ru else "Lowest worst mean", result["winners"]["worst"])


if __name__ == "__main__":
    main()
