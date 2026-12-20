"""Six paired requests. All replies in mix.json are synthetic, in compact/large order."""

import argparse
from itertools import product
import json

from escalation import effect
from experiment import MODES, evaluate, read, route, summarize


PAIRS = read("mix.json")
TARIFFS = read("cases.json")["tariffs"]
GATE = read("policy.json")["gate"]
MODELS = ("compact", "large")


def letter(pair, boxed):
    n, size = pair["boxes"], pair["size"]
    if boxed:
        boxes = "короба" if n < 5 else "коробов"
        packs = "упаковки" if size == 4 else "упаковок"
        amount = f"{n} {boxes} по {size} {packs}"
    else:
        amount = f'{pair["packs"]} упаковок'
    return {"id": pair["id"], "text": f'{pair["order"]}. Добавьте к заказу {amount}.'}


def command(pair, qty):
    return {"order": pair["order"], "action": "add", "qty": qty}


def compare(mask, budget):
    if len(mask) != len(PAIRS) or set(mask) - {"0", "1"}:
        raise ValueError("Use one binary digit per request")
    if type(budget) is not int or budget < 0:
        raise ValueError("Expected a nonnegative integer budget")
    runs = {mode: [] for mode in MODES}
    trace = []
    for pair, bit in zip(PAIRS, mask):
        case = letter(pair, bit == "1")
        replies = pair["boxed" if bit == "1" else "plain"]

        def replay(model, key):
            return json.dumps(command(pair, replies[MODELS.index(model)]))

        raw = {mode: route(case, mode, GATE, budget, TARIFFS, replay) for mode in MODES}
        expected = command(pair, pair["packs"])
        for mode, row in raw.items():
            runs[mode].append(evaluate(row, expected))
        trace.append({**case, "expected": expected,
                      "effect": effect(runs["compact"][-1], runs["cascade"][-1])})
    return {"mask": mask, "budget": budget, "gate": GATE, "cases": trace,
            "rows": runs, "summary": {k: summarize(v) for k, v in runs.items()}}


def bundle():
    # The site uses the very same runs as the CLI, including withheld commands.
    for budget in (6, 5):
        for bits in product("01", repeat=len(PAIRS)):
            result = compare("".join(bits), budget)
            yield {"mask": result["mask"], "budget": budget, "summary": result["summary"],
                   "effects": [row["effect"] for row in result["cases"]]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mask", help="e.g. 100000 or 111110 (1 = boxes)")
    parser.add_argument("--budget", type=int, default=6)
    parser.add_argument("--lang", choices=("ru", "en"), default="en")
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--json", action="store_true")
    output.add_argument("--bundle", action="store_true")
    args = parser.parse_args()
    if args.budget < 0:
        parser.error("Budget must be nonnegative")
    if args.bundle:
        print(json.dumps({"pairs": PAIRS, "runs": list(bundle())}, separators=(",", ":")))
        return
    masks = [args.mask] if args.mask is not None else ["100000", "111110"]
    try:
        results = [compare(mask, args.budget) for mask in masks]
    except ValueError as exc:
        parser.error(str(exc))
    if args.json:
        print(json.dumps(results, ensure_ascii=False, indent=2))
        return
    ru = args.lang == "ru"
    for result in results:
        print(result["mask"], "лимит" if ru else "budget", args.budget)
        print("способ | переходы | верно | ошибки | пропуски | расход | за верный" if ru else
              "policy | escalations | correct | errors | held | spend | per correct")
        for mode, s in result["summary"].items():
            rate = f'{s["cost"] / s["correct"]:.2f}' if s["correct"] else "—"
            print(MODES[mode] if ru else mode, s["escalations"], s["correct"],
                  s["wrong"] + s["invalid"], s["withheld"], s["cost"],
                  rate.replace(".", ",") if ru else rate, sep=" | ")
        print("  ".join(f'{r["id"]}={r["effect"]}' for r in result["cases"]))


if __name__ == "__main__":
    main()
