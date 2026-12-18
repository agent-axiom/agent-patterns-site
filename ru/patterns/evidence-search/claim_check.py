"""Check the same draft as a whole and claim by claim, using E2's evidence."""

import argparse
import json

from experiment import DEFAULT_DATA, Library, execute

QUESTIONS = ("allowed", "limit", "free")


def verdict(claim, facts):
    fact = facts.get(claim["key"])
    if fact is None:
        return "unknown"
    if claim["value"] != fact["value"]:
        return "contradicted"
    if set(claim["refs"]) != set(fact["refs"]):
        return "wrong_citation"
    return "supported"


def review(claims, facts):
    checks = []
    seen = set()
    for claim in claims:
        key = claim["key"]
        if key not in QUESTIONS or key in seen:
            raise ValueError(f"Unknown or duplicate claim: {key}")
        seen.add(key)
        expected_type = int if key == "limit" else bool
        if type(claim["value"]) is not expected_type:
            raise ValueError(f"Invalid value for {key}")
        checks.append({**claim, "status": verdict(claim, facts)})

    kept = [c["key"] for c in checks if c["status"] == "supported"]
    whole = kept if len(kept) == len(checks) else []
    return {
        "checks": checks,
        "whole": whole,
        "per_claim": kept,
        "unanswered": [key for key in QUESTIONS if key not in kept],
    }


def compare(data, case_id=None, budget=2, wrong_cite=False):
    request = next(case for case in data["cases"] if case["id"] == "E2")
    run = execute(
        Library(data["docs"], request["unavailable"]),
        query=request["query"], edition=request["edition"], group=request["group"],
        day=request["day"], mode="repeat", budget=budget, wrong_cite=False,
    )
    facts = {fact["key"]: fact for fact in run["claims"]}
    results = []
    for draft in data["drafts"]:
        if case_id is not None and draft["id"] != case_id:
            continue
        claims = [
            {**claim, "refs": ["base-v2"]} if wrong_cite and claim["key"] == "limit"
            else claim
            for claim in draft["claims"]
        ]
        results.append({"id": draft["id"], **review(claims, facts)})
    if not results:
        raise ValueError(f"Unknown case: {case_id}")
    return {"reads": run["reads"], "facts": facts, "results": results}


def sentence(item, lang):
    ru = lang == "ru"
    value = item["value"]
    if item["key"] == "limit":
        return f"Последний день подачи — {value}-й." if ru else f"The last day to apply is day {value}."
    if item["key"] == "allowed":
        if ru:
            return "Сегодня вы успеваете." if value else "Срок уже истёк."
        return "You are in time today." if value else "The deadline has passed."
    if ru:
        return "Выгрузка бесплатна." if value else "Выгрузка платная."
    return "The export is free." if value else "There is a fee for the export."


def main():
    data = json.loads(DEFAULT_DATA.read_text(encoding="utf-8"))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=[row["id"] for row in data["drafts"]])
    parser.add_argument("--budget", type=int, choices=(1, 2), default=2)
    parser.add_argument("--wrong-cite", action="store_true", help="cite § 4 for the pilot limit")
    parser.add_argument("--lang", choices=("ru", "en"), default="en")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    report = compare(data, args.case, args.budget, args.wrong_cite)
    if args.json:
        print(json.dumps(report, indent=2))
        return

    print("reads:", ", ".join(step["id"] for step in report["reads"]))
    for row in report["results"]:
        print(row["id"])
        for item in row["checks"]:
            print(f"  {item['key']}: {item['status']} — {sentence(item, args.lang)}")
        for policy in ("whole", "per_claim"):
            reply = [
                f"{sentence(item, args.lang)} [{', '.join(item['refs'])}]"
                for item in row["checks"] if item["key"] in row[policy]
            ]
            print(f"  {policy}: {' '.join(reply) or '—'}")
        print("  unanswered (per_claim):", ", ".join(row["unanswered"]) or "—")


if __name__ == "__main__":
    main()
