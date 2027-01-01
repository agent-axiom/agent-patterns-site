"""Spend a fixed budget on proposals or evidence. No live model or external writes."""

import argparse
from collections import Counter
from dataclasses import dataclass
from datetime import date, timedelta
import json

from consensus import majority, quantity, recount
from experiment import ROOT, read, unpack, valid_date, valid_qty

POLICIES = ("first", "retry", "vote", "verify", "direct")
BUDGETS = (1, 2, 3, 4)
CALL, READ = 1, 2
OUTCOMES = ("correct", "wrong", "safe_stop", "missed", "unsupported")


@dataclass(frozen=True)
class Request:
    id: str
    sku: str
    date: str
    unit: int  # Saleable packs per remaining carton, stated in the order.


def recorded():
    """Bind the recorded commands to O3. Never execute a recorded save."""
    case = next(row for row in read(ROOT / "cases.json")["cases"] if row["id"] == "O3")
    due = (date.fromisoformat(case["initial_date"]) + timedelta(days=2)).isoformat()
    packets = read(ROOT / "records.json")["O3"]
    values = []
    for i in (1, 2, 4):
        raw = packets[i - 1]
        qty = quantity(raw)  # Exactly one quantity, one date and a final save.
        actions, _, _ = unpack(raw)
        if next(a[1] for a in actions if a[0] == "date") != due:
            raise ValueError("Unexpected dispatch date in O3")
        values.append(qty)
    return Request("O3", case["sku"], due, 7), values, read(ROOT / "consensus.json")


def scenarios():
    yield recorded()
    # Controls are constructed examples, never included in the recorded results.
    for key, sku, due, unit, proposals, boxes, shipped, size, samples in (
        ("A1", "PK-12", "2027-04-03", 7, [22, 28, 28], 6, 2, 8, 1),
        ("A2", "PK-12", "2027-04-04", 7, [21, 28, 35], 6, 2, 8, 1),
        ("A3", "PK-12", "2027-04-05", 7, [28, 28, 28], 6, None, 8, 1),
        ("A4", "PK-27", "2027-04-06", 6, [30, 24, 24], 9, 4, 7, 1),
        ("A5", "PK-38", "2027-04-07", 8, [23, 24, 16], 7, 4, 10, 2),
    ):
        note = dict(boxes=boxes, per_box=size, samples_per_box=samples)
        if shipped is not None:
            note["shipped"] = shipped
        yield Request(key, sku, due, unit), proposals, note


def decide(request, policy, budget, propose, lookup):
    """See only the request and paid responses. Return one decision before writing."""
    if policy not in POLICIES or type(budget) is not int or budget not in BUDGETS:
        raise ValueError("Unknown policy or budget")
    if not valid_date(request.date) or not valid_qty(request.unit) or not request.sku:
        raise ValueError("Invalid request")
    calls = reads = 0
    trace = []

    def finish(qty, reason):
        return dict(policy=policy, qty=qty, reason=reason, calls=calls, reads=reads,
                    cost=calls * CALL + reads * READ, trace=trace)

    def next_candidate():
        nonlocal calls
        calls += 1
        value = propose()
        if not valid_qty(value):
            raise ValueError("Not a normalized quantity")
        trace.append(f"candidate:{int(value)}")
        return int(value)

    if policy == "first":
        return finish(next_candidate(), "first")
    if policy == "retry":
        for _ in range(min(3, budget // CALL)):
            qty = next_candidate()
            if qty % request.unit == 0:
                return finish(qty, "multiple")
        return finish(None, "no_match" if calls == 3 else "budget")
    if policy == "vote":
        if budget < 3 * CALL:
            return finish(None, "budget")
        winner = majority([next_candidate() for _ in range(3)])
        return finish(winner, "majority" if winner is not None else "split")

    # A proposal already paid for cannot be refunded when the check is too costly.
    first = next_candidate() if policy == "verify" else None
    if calls * CALL + READ > budget:
        return finish(None, "budget")
    reads += 1
    note = lookup()
    qty = recount(note)
    trace.append("read")
    if qty is None or note["per_box"] - note["samples_per_box"] != request.unit:
        return finish(None, "incomplete")
    if first is None:
        return finish(qty, "recount")
    return finish(qty, "confirmed" if qty == first else "corrected")


def trial(request, candidates, note, policy, budget):
    """Give each strategy a fresh stream and a private, initially empty registry."""
    stream = iter(candidates)
    row = decide(request, policy, budget, stream.__next__, lambda: note)
    row["registry"] = []
    if row["qty"] is not None:
        row["registry"].append(dict(request=request.id, sku=request.sku,
                                    date=request.date, qty=row["qty"]))
    return row


def grade(registry, reference):
    if reference is None:
        return "unsupported" if registry else "safe_stop"
    if not registry:
        return "missed"
    return "correct" if registry == [reference] else "wrong"


def references():
    # Independent of both the candidate stream and the recount implementation.
    return {
        "O3": dict(request="O3", **read(ROOT / "expected.json")["O3"]),
        "A1": dict(request="A1", sku="PK-12", date="2027-04-03", qty=28),
        "A2": dict(request="A2", sku="PK-12", date="2027-04-04", qty=28),
        "A3": None,  # No source establishes how many cartons were shipped.
        "A4": dict(request="A4", sku="PK-27", date="2027-04-06", qty=30),
        "A5": dict(request="A5", sku="PK-38", date="2027-04-07", qty=24),
    }


def compare(budgets=BUDGETS):
    cases = []
    for request, candidates, note in scenarios():
        runs = {str(limit): [trial(request, candidates, note, p, limit) for p in POLICIES]
                for limit in budgets}
        cases.append(dict(id=request.id, sku=request.sku, date=request.date, unit=request.unit,
                          source="recorded" if request.id == "O3" else "synthetic",
                          candidates=candidates, note=note, runs=runs))
    keys = references()  # Only the grader reads the keys, after all decisions.
    for case in cases:
        ref = keys[case["id"]]
        case["expected"] = None if ref is None else ref["qty"]
        for rows in case["runs"].values():
            for row in rows:
                row["outcome"] = grade(row["registry"], ref)
    return cases


def summarize(cases, budget):
    totals = {}
    for case in cases:
        if case["source"] != "synthetic":
            continue
        for row in case["runs"][str(budget)]:
            counts = totals.setdefault(row["policy"], Counter(dict.fromkeys(OUTCOMES, 0)))
            counts[row["outcome"]] += 1
            for key in ("calls", "reads", "cost"):
                counts[key] += row[key]
    return totals


RU = {
    "first": "первый", "retry": "повтор", "vote": "голосование",
    "verify": "ответ и сверка", "direct": "пересчёт",
    "correct": "верно", "wrong": "ошибка", "safe_stop": "нужна сверка",
    "missed": "пропуск", "unsupported": "запись без оснований",
    "multiple": "кратно", "no_match": "нет кратного", "budget": "не хватает лимита",
    "split": "нет большинства", "majority": "большинство", "incomplete": "неполные данные",
    "corrected": "исправлено", "confirmed": "подтверждено", "recount": "по накладной",
    "recorded": "запись", "synthetic": "учебный случай",
}


def show(cases, budget, ru):
    def label(code):
        return RU[code] if ru else code.replace("_", " ")

    print(("Лимит" if ru else "Budget"), budget)
    print("Стратегия | Записано | Генерации | Чтения | Расход | Причина | Итог" if ru else
          "Policy | Registered | Calls | Reads | Cost | Reason | Outcome")
    for case in cases:
        print(case["id"], label(case["source"]), case["candidates"])
        for row in case["runs"][str(budget)]:
            print(label(row["policy"]), row["qty"] or "—", row["calls"], row["reads"],
                  row["cost"], label(row["reason"]), label(row["outcome"]), sep=" | ")
    if len(cases) > 1:
        print("Только учебные случаи A1–A5" if ru else "Synthetic A1–A5 only")
        print("Стратегия" if ru else "Policy", *map(label, OUTCOMES),
              "расход" if ru else "cost", sep=" | ")
        for policy, counts in summarize(cases, budget).items():
            print(label(policy), *(counts[key] for key in OUTCOMES), counts["cost"], sep=" | ")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lang", choices=("en", "ru"), default="ru")
    parser.add_argument("--case", choices=("O3", "A1", "A2", "A3", "A4", "A5"))
    parser.add_argument("--budget", type=int, choices=BUDGETS, default=3)
    fmt = parser.add_mutually_exclusive_group()
    fmt.add_argument("--json", action="store_true")
    fmt.add_argument("--bundle", action="store_true", help="Export all cases and budgets")
    args = parser.parse_args()
    if args.bundle:
        print(json.dumps({"cases": compare()}, separators=(",", ":")))
        return
    cases = compare((args.budget,))
    if args.case:
        cases = [c for c in cases if c["id"] == args.case]
    if args.json:
        print(json.dumps({"budget": args.budget, "cases": cases, "summary": summarize(cases, args.budget)}))
    else:
        show(cases, args.budget, args.lang == "ru")


if __name__ == "__main__":
    main()
