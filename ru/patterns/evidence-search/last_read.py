"""Spend the final read on a deadline check or the missing fee in E14."""

import argparse
import json

from claim_check import QUESTIONS, compare as check_draft
from experiment import DEFAULT_DATA, Library


def fee_for(doc, request, plan):
    facts = doc["facts"]
    if (doc["edition"] != request["edition"]
            or facts["plan"] != plan
            or facts["group"] != request["group"]
            or facts["channel"] != "portal"):
        return None
    price = facts.get("rubles")
    if type(price) is not int or price < 0:
        return None
    return price


def spend(library, start, request, plan, policy, budget):
    reads = start["reads"].copy()
    answers = {key: start["facts"][key] for key in start["results"][0]["per_claim"]}
    query = None
    reason = "budget"
    if len(reads) < budget:
        if policy == "recheck":
            target = answers["limit"]["refs"][0]
        else:
            terms = ["fee", "portal", "plan-" + plan]
            hits = library.search(terms)
            query = {"terms": terms, "hits": hits}
            target = hits[0] if hits else None

        reason = "no_hit"
        if target is not None:
            doc = library.read(target)
            reads.append({"id": target, "available": doc is not None})
            if doc is None:
                reason = "unavailable"
            elif policy == "recheck":
                if doc["facts"]["days"] != answers["limit"]["value"]:
                    raise ValueError("The snapshot changed during the experiment")
                reason = "confirmed"
            else:
                price = fee_for(doc, request, plan)
                reason = "no_applicable_price"
                if price is not None:
                    answers["free"] = {"key": "free", "value": price == 0,
                                       "rubles": price, "refs": [target]}
                    reason = "priced"

    return {
        "reads": reads, "query": query, "reason": reason, "answers": answers,
        "unanswered": [key for key in QUESTIONS if key not in answers],
    }


def compare(data, case_id=None, budget=3, unavailable=()):
    if budget not in (2, 3):
        raise ValueError("Use a total budget of 2 or 3 reads")
    start = check_draft(data, "E14", budget=2)
    if start["results"][0]["unanswered"] != ["free"]:
        raise ValueError("E14 must already establish eligibility and the deadline")
    request = next(row for row in data["cases"] if row["id"] == "E2")
    task = data["last_read"]
    results = []
    for case in task["cases"]:
        if case_id is not None and case["id"] != case_id:
            continue
        row = dict(case)
        for policy in ("recheck", "tariff"):
            library = Library(data["docs"] + task["fees"], unavailable)
            row[policy] = spend(library, start, request, case["plan"], policy, budget)
        results.append(row)
    if not results:
        raise ValueError(f"Unknown case: {case_id}")
    return {"budget": budget, "results": results}


def main():
    data = json.loads(DEFAULT_DATA.read_text(encoding="utf-8"))
    task = data["last_read"]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=[c["id"] for c in task["cases"]])
    parser.add_argument("--budget", type=int, choices=(2, 3), default=3)
    parser.add_argument("-u", "--unavailable", choices=[doc["id"] for doc in task["fees"]])
    parser.add_argument("--lang", choices=("ru", "en"), default="en")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    missing = [args.unavailable] if args.unavailable else []
    report = compare(data, args.case, args.budget, missing)
    if args.json:
        print(json.dumps(report, indent=2))
        return

    ru = args.lang == "ru"
    for row in report["results"]:
        print(row["id"], row["plan"])
        for policy in ("recheck", "tariff"):
            run = row[policy]
            path = " -> ".join(step["id"] for step in run["reads"])
            print(f"  {policy}: {path} ({run['reason']})")
            answers = run["answers"]
            fee = answers.get("free")
            label = "цена неизвестна" if ru else "fee unknown"
            if fee is not None:
                price = fee["rubles"]
                label = f"{price} руб." if ru else f"RUB {price}"
                label += f" [{fee['refs'][0]}]"
            print(f"    {len(answers)}/{len(QUESTIONS)} · {label}")


if __name__ == "__main__":
    main()
