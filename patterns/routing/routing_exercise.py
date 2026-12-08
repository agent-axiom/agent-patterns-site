"""Choose a route for the two-task request and check which tasks it covers."""

import argparse
import json
from pathlib import Path

from compare_split import rank_pass
from task_coverage import LIMIT, measure_coverage

SCOPES = {
    "reports": ("reports",),
    "whole": ("reports", "access"),
    "guide": ("guide",),
}
ROUTES = (*SCOPES, "split")


def search_route(data, route):
    sections = data["sections"]
    if route == "split":
        return [
            rank_pass(task["query"], task["section"], sections[task["section"]], 1)
            for task in data["tasks"]
        ]
    scope = SCOPES[route]
    candidates = [article for section in scope for article in sections[section]]
    return [rank_pass(data["query"], "+".join(scope), candidates, LIMIT)]


def evaluate_route(data, tasks, route):
    all_ids = [article["id"] for section in data["sections"].values() for article in section]
    known_ids = set(all_ids)
    if len(known_ids) != len(all_ids):
        raise ValueError("Article IDs must be unique.")

    passes = search_route(data, route)
    returned = [article for step in passes for article in step["returned"]]
    result = measure_coverage(tasks, returned, known_ids)
    candidate_ids = {match["id"] for step in passes for match in step["ranking"]}
    excluded = [
        task["id"] for task in tasks
        if task["id"] in result["uncovered"] and candidate_ids.isdisjoint(task["accepts"])
    ]
    return {
        "id": data["id"],
        "route": route,
        "query": data["query"],
        "limit": LIMIT,
        "articles_scored": sum(len(step["ranking"]) for step in passes),
        "passes": passes,
        **result,
        "excluded_by_route": excluded,
        "within_scope_but_missing": [task for task in result["uncovered"] if task not in excluded],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--route", choices=ROUTES, required=True, help="search route to try")
    parser.add_argument("--json", action="store_true", help="show queries, rankings and per-task coverage")
    args = parser.parse_args()
    root = Path(__file__).resolve().parent
    data = json.loads((root / "routing_exercise_case.json").read_text(encoding="utf-8"))
    reference = json.loads((root / "routing_exercise_reference.json").read_text(encoding="utf-8"))
    result = evaluate_route(data, reference["tasks"], args.route)

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return
    print(f"{result['id']} [{result['route']}]: {result['query']}")
    for step in result["passes"]:
        scores = ", ".join(f"{match['id']}={len(match['words'])}" for match in step["ranking"])
        print(f"  {step['section']}: {scores}")
    print(f"  Articles scored: {result['articles_scored']}")
    print(f"  Returned (limit {result['limit']}): {', '.join(result['returned']) or 'none'}")
    for task, hits in result["hits"].items():
        print(f"  {task}: {', '.join(hits) or 'uncovered'}")
    print(f"  Coverage: {result['covered']}/{result['task_count']}")
    print(f"  Outside the route: {', '.join(result['excluded_by_route']) or 'none'}")
    print(f"  In scope, missing from results: {', '.join(result['within_scope_but_missing']) or 'none'}")


if __name__ == "__main__":
    main()
