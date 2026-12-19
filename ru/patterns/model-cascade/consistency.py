"""Replay T1–T6 with one controlled field change. No model calls or writes."""

import argparse
import json
import re

from experiment import DEFAULT_BUDGET, parse, read

# Only this correction form assigns a role to every number in the message.
FORM = re.compile(
    r"Заказ (?P<order>Z-[0-9]{4})\. Сейчас [0-9]+ упаков(?:ка|ки|ок)\. "
    r"В первом письме я просил довести до [0-9]+\. "
    r"Уточняю окончательную цифру: оставьте всего "
    r"(?P<total>[1-9][0-9]*) упаков(?:ка|ки|ок)\."
)
SCENARIOS = ("stale", "original", "both-stale", "unconfirmed")


def check(raw, text, gate):
    answer, errors = parse(raw)
    if errors:
        return None, "invalid"
    if gate == "schema":
        return answer, "complete"
    match = FORM.fullmatch(text)
    if not match:
        return answer, "unchecked"
    if answer["order"] != match["order"]:
        return None, "order_conflict"
    if answer["action"] != "set":
        return None, "action_conflict"
    if answer["qty"] != int(match["total"]):
        return None, "qty_conflict"
    return answer, "consistent"


def route(case, gate, budget, tariffs, records):
    key = case["id"]
    cost, trace = 0, []
    for model in ("compact", "large"):
        if cost + tariffs[model] > budget:
            trace.append("budget")
            break
        cost += tariffs[model]
        answer, verdict = check(records[model][key], case["text"], gate)
        trace.append(f"{model}/{verdict}")
        if answer is not None:
            return answer, cost, trace
    return None, cost, trace


def replay(scenario, budget):
    data, records = read("cases.json"), read("records.json")
    if scenario in ("stale", "both-stale"):
        control = data["control"]
        for model in ("compact", "large") if scenario == "both-stale" else ("compact",):
            records[model][control["case"]] = json.dumps(control["answer"])
    elif scenario == "unconfirmed":
        proposal = json.loads(records["compact"]["T5"])
        proposal["qty"] = 19
        records["compact"]["T5"] = json.dumps(proposal)

    return {
        gate: {
            case["id"]: route(case, gate, budget, data["tariffs"], records)
            for case in data["cases"]
            if case["split"] == "test"
        }
        for gate in ("schema", "consistency")
    }


def show(runs):
    expected = read("expected.json")
    for gate, rows in runs.items():
        print(f"\n{gate}")
        correct = wrong = held = total = 0
        for key, (answer, cost, trace) in rows.items():
            total += cost
            if answer is None:
                held += 1
                result = "held"
            else:
                ok = answer == expected[key]
                correct += int(ok)
                wrong += int(not ok)
                status = "correct" if ok else "wrong"
                result = (
                    f"{status} {answer['order']} {answer['action']} {answer['qty']}"
                )
            print(key, " -> ".join(trace), result, f"cost={cost}")
        unit = f"{total / correct:.2f}" if correct else "n/a"
        print(
            f"correct={correct} wrong={wrong} held={held} cost={total} per_correct={unit}"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", choices=SCENARIOS, default="stale")
    parser.add_argument("--budget", type=int, default=DEFAULT_BUDGET)
    args = parser.parse_args()
    if args.budget < 0:
        parser.error("Budget must be nonnegative.")
    print(f"scenario={args.scenario} budget={args.budget}")
    show(replay(args.scenario, args.budget))
