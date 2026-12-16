"""Choose a pilot deadline by search rank or by the submission date."""

import argparse
import json
from datetime import date

from experiment import DEFAULT_DATA, Library, applicable_rule, make_claims, score

QUERY = ["выгрузка", "пилот", "срок"]
POLICIES = ("rank", "as_of")


def covers(row, submitted):
    start = date.fromisoformat(row["start"])
    if row["end"] is None:
        return start <= submitted
    end = date.fromisoformat(row["end"])
    return start <= submitted < end


def execute(library, editions, closed, submitted, policy, budget):
    if policy not in POLICIES or type(budget) is not int or budget not in (1, 2):
        raise ValueError("Expected rank or as_of and a budget of 1 or 2 reads")
    if submitted < closed:
        raise ValueError("The request predates the report closing date")

    # The index includes addresses and edition dates. Reading a passage costs one.
    by_rule = {row["rule"]: row for row in editions}
    hits = [key for key in library.search(QUERY) if key in by_rule]
    reads = []
    result = {"hits": hits, "reads": reads, "claims": [], "edition": None}
    if not hits:
        return {**result, "stop": "no_hits"}
    if policy == "rank":
        row = by_rule[hits[0]]
    else:
        active = [entry for entry in editions if covers(entry, submitted)]
        if len(active) != 1:
            return {**result, "stop": "gap" if not active else "overlap"}
        row = active[0]
        if row["rule"] not in hits:
            return {**result, "stop": "no_applicable_hit"}
        result["date_ref"] = "sources.html#editions"

    result["edition"] = row["edition"]
    passages = []
    for key, kind in (("rule", "appendix"), ("base", "base")):
        source_id = row[key]
        if len(reads) == budget:
            return {**result, "stop": "budget", "pending": source_id}
        doc = library.read(source_id)
        reads.append({"id": source_id, "available": doc is not None})
        if doc is None:
            return {**result, "stop": "unavailable"}
        if doc["edition"] != row["edition"] or doc["kind"] != kind:
            return {**result, "stop": "mismatch"}
        passages.append(doc)

    appendix, base = passages
    if applicable_rule(base, [appendix], "pilot") is None:
        return {**result, "stop": "mismatch"}
    day = (submitted - closed).days
    result["claims"] = make_claims(base, appendix, day)
    return {**result, "stop": "complete", "day": day}


def compare(data, case_id=None, budget=2):
    results = []
    for case in data["dated_cases"]:
        if case_id is not None and case["id"] != case_id:
            continue
        row = {"id": case["id"], "closed": case["closed"], "submitted": case["submitted"]}
        for policy in POLICIES:
            run = execute(
                Library(data["docs"], []), data["editions"],
                date.fromisoformat(case["closed"]), date.fromisoformat(case["submitted"]),
                policy, budget,
            )
            run["score"] = score(run, case["expected"])
            row[policy] = run
        results.append(row)
    if not results:
        raise ValueError(f"Unknown case: {case_id}")
    return {"budget": budget, "query": QUERY, "results": results}


def main():
    data = json.loads(DEFAULT_DATA.read_text(encoding="utf-8"))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=[case["id"] for case in data["dated_cases"]])
    parser.add_argument("--budget", type=int, choices=(1, 2), default=2)
    parser.add_argument("--json", action="store_true", help="show hits, reads, claims and scores")
    args = parser.parse_args()
    report = compare(data, args.case, args.budget)
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return
    for case in report["results"]:
        print(f"{case['id']}  closed={case['closed']}  submitted={case['submitted']}")
        for policy in POLICIES:
            run = case[policy]
            ids = [step["id"] for step in run["reads"]]
            print(f"  {policy}: {run['stop']}, reads={len(ids)} ({', '.join(ids)})")
            if run["claims"]:
                facts = {claim["key"]: claim["value"] for claim in run["claims"]}
                print(f"    day={run['day']} limit={facts['limit']} allowed={facts['allowed']}")
                print(f"    supported={run['score']['supported']}/3")
            if "pending" in run:
                print(f"    Not read: {run['pending']}")


if __name__ == "__main__":
    main()
