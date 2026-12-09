"""Compare stopping and two ways to search once more for an uncovered task."""

import argparse
import json
from pathlib import Path

from compare_split import rank_pass
from task_coverage import LIMIT, measure_coverage

POLICIES = ("stop", "focused", "broad")


def choose_articles(tasks, returned, offers):
    return {
        task["id"]: next(
            (article for article in returned if offers[article].issuperset(task["requires"])),
            None,
        )
        for task in tasks
    }


def run_policy(data, policy, budget, stale_tags=False):
    sections = data["sections"]
    tasks = data["tasks"]
    catalog = [article for articles in sections.values() for article in articles]
    offers = {article["id"]: set(article["offers"]) for article in catalog}
    if stale_tags:
        offers[data["stale_article_id"]].update(tasks[1]["requires"])

    first_section = tasks[0]["section"]
    first_candidates = sections[first_section]
    passes = []
    selected = dict.fromkeys(task["id"] for task in tasks)
    reason = "initial_budget"

    if len(first_candidates) <= budget:
        first = rank_pass(data["query"], first_section, first_candidates, LIMIT)
        passes.append(first)
        selected = choose_articles(tasks, first["returned"], offers)
        missing = next((task for task in tasks if selected[task["id"]] is None), None)
        if missing is None:
            reason = "metadata_complete"
        elif policy == "stop":
            reason = "no_follow_up"
        else:
            section = missing["section"] if policy == "focused" else None
            candidates = catalog if section is None else sections[section]
            remaining = budget - len(first["ranking"])
            reason = "follow_up_budget"
            if len(candidates) <= remaining:
                second = rank_pass(missing["query"], section, candidates, 1)
                passes.append({**second, "task": missing["id"]})
                # Keep the first evidence for each task. A later pass only fills gaps.
                previous = [article for article in selected.values() if article is not None]
                selected = choose_articles(tasks, previous + second["returned"], offers)
                reason = "follow_up_finished" if all(selected.values()) else "follow_up_incomplete"

    return {
        "articles_scored": sum(len(step["ranking"]) for step in passes),
        "passes": passes,
        "selected": selected,
        "stop_reason": reason,
    }


def evaluate(data, reference, budget, stale_tags=False):
    article_ids = {article["id"] for articles in data["sections"].values() for article in articles}
    results = {}
    for mode in POLICIES:
        result = run_policy(data, mode, budget, stale_tags)
        returned = list(dict.fromkeys(
            article for article in result["selected"].values() if article is not None
        ))
        results[mode] = {**result, "coverage": measure_coverage(reference, returned, article_ids)}
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--budget", type=int, default=6, help="maximum query–article scores")
    parser.add_argument("--stale-tags", action="store_true", help="add unsupported metadata to the CSV article")
    parser.add_argument("--json", action="store_true", help="include scores, selected articles and reference coverage")
    args = parser.parse_args()
    if args.budget < 0:
        parser.error("--budget must be non-negative.")
    root = Path(__file__).resolve().parent
    data = json.loads((root / "retry_search_cases.json").read_text(encoding="utf-8"))
    reference = json.loads((root / "retry_search_reference.json").read_text(encoding="utf-8"))
    results = evaluate(data, reference["tasks"], args.budget, args.stale_tags)
    if args.json:
        print(json.dumps({"budget": args.budget, "stale_tags": args.stale_tags, "results": results},
                         ensure_ascii=False, indent=2))
        return
    print(f"{data['id']}: {data['query']}")
    for mode, result in results.items():
        coverage = result["coverage"]
        selected = sum(article is not None for article in result["selected"].values())
        print(
            f"{mode}: {result['articles_scored']}/{args.budget} scores, "
            f"{selected}/{coverage['task_count']} tasks by metadata, "
            f"{coverage['covered']}/{coverage['task_count']} by reference, {result['stop_reason']}"
        )
        print(f"  Returned: {', '.join(coverage['returned']) or 'none'}")


if __name__ == "__main__":
    main()
