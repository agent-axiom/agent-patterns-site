"""Measure which requested tasks a returned set of articles covers."""

import argparse
import json
from pathlib import Path

LIMIT = 2


def measure_coverage(tasks, returned, article_ids):
    task_ids = [task["id"] for task in tasks]
    if not task_ids or len(task_ids) != len(set(task_ids)):
        raise ValueError("Provide tasks with unique IDs.")
    if len(returned) > LIMIT or len(set(returned)) != len(returned):
        raise ValueError(f"Return at most {LIMIT} distinct articles.")
    if not article_ids.issuperset(returned):
        raise ValueError("The results contain an unknown article ID.")

    accepted = set()
    hits = {}
    for task in tasks:
        acceptable = set(task["accepts"])
        if not acceptable or not article_ids.issuperset(acceptable):
            raise ValueError(f"{task['id']}: label at least one known article.")
        accepted.update(acceptable)
        hits[task["id"]] = [article for article in returned if article in acceptable]

    uncovered = [task for task in task_ids if not hits[task]]
    return {
        "returned": returned,
        "hits": hits,
        "covered": len(tasks) - len(uncovered),
        "task_count": len(tasks),
        "uncovered": uncovered,
        "complete": not uncovered,
        "irrelevant": [article for article in returned if article not in accepted],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", help="show one candidate result by case ID")
    parser.add_argument(
        "--dataset", type=Path, default=Path(__file__).with_name("coverage_cases.json"),
        help="load a different set of tasks, labels, and results",
    )
    parser.add_argument("--json", action="store_true", help="print the per-task report as JSON")
    args = parser.parse_args()
    dataset = json.loads(args.dataset.read_text(encoding="utf-8"))
    article_ids = set(dataset["articles"])
    rows = [
        {"id": case["id"], **measure_coverage(dataset["tasks"], case["returned"], article_ids)}
        for case in dataset["cases"]
        if args.case is None or case["id"] == args.case
    ]
    if not rows:
        parser.error(f"No matching case in {args.dataset.name}")
    report = {"query": dataset["query"], "limit": LIMIT, "cases": rows}
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(report["query"])
        for row in rows:
            outcome = "complete" if row["complete"] else "incomplete"
            print(f"\n{row['id']}: {row['covered']}/{row['task_count']} tasks ({outcome})")
            print(f"  Articles: {', '.join(row['returned']) or 'none'}")
            for task, hits in row["hits"].items():
                print(f"  {task}: {', '.join(hits) or 'uncovered'}")
            print(f"  Irrelevant results: {', '.join(row['irrelevant']) or 'none'}")


if __name__ == "__main__":
    main()
