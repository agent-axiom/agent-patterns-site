"""Measure the effect of paid second calls on paired T1–T6 replies offline."""

import argparse
import json
from collections import Counter

from experiment import evaluate, read, route, summarize

SCENARIOS = ("original", "extra-zero", "one-box", "mixed")


def replay(scenario, budget):
    records = read("records.json")

    def change_qty(model, key, qty):
        answer = json.loads(records[model][key])
        answer["qty"] = qty
        records[model][key] = json.dumps(answer)

    if scenario in ("extra-zero", "mixed"):
        change_qty("compact", "T1", 30)
    if scenario in ("one-box", "mixed"):
        change_qty("large", "T3", 6)

    def call(model, key):
        return records[model][key]

    data = read("cases.json")
    gate = read("policy.json")["gate"]
    return {
        mode: {
            case["id"]: route(case, mode, gate, budget, data["tariffs"], call)
            for case in data["cases"]
            if case["split"] == "test"
        }
        for mode in ("compact", "cascade")
    }


def effect(first, final):
    if final["reason"] != "fallback":
        return final["reason"]
    ok = final["correct"]
    if first["correct"]:
        return "confirmed" if ok else "spoiled"
    return "fixed" if ok else "still_wrong"


def command(row):
    answer = row["output"]
    if answer is None:
        return row["status"]
    return f"{answer['order']} {answer['action']} {answer['qty']}"


def report(runs):
    expected = read("expected.json")
    scores = {
        mode: {key: evaluate(row, expected[key]) for key, row in rows.items()}
        for mode, rows in runs.items()
    }
    counts = Counter()
    for key, first in scores["compact"].items():
        final = scores["cascade"][key]
        label = effect(first, final)
        counts[label] += 1
        if final["reason"] != "accepted":
            print(key, command(first), "->", command(final), label)

    before, after = [
        summarize(list(scores[m].values())) for m in ("compact", "cascade")
    ]
    for name, s in (("compact", before), ("cascade", after)):
        unit = f"{s['cost'] / s['correct']:.2f}" if s["correct"] else "n/a"
        print(
            f"{name}: correct={s['correct']}/{s['total']} wrong={s['wrong']} "
            f"held={s['withheld']} cost={s['cost']} per_correct={unit}"
        )

    print(
        f"paid={after['large_calls']} fixed={counts['fixed']} spoiled={counts['spoiled']} "
        f"confirmed={counts['confirmed']} still_wrong={counts['still_wrong']}"
    )
    print(
        f"paid_net={counts['fixed'] - counts['spoiled']:+d} "
        f"queue_net={after['correct'] - before['correct']:+d} "
        f"extra_cost={after['cost'] - before['cost']}"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", choices=SCENARIOS, default="mixed")
    parser.add_argument("--budget", type=int, default=read("policy.json")["budget"])
    args = parser.parse_args()
    if args.budget < 0:
        parser.error("Budget must be nonnegative.")
    print(f"scenario={args.scenario} budget={args.budget}")
    report(replay(args.scenario, args.budget))
