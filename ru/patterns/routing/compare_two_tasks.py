#!/usr/bin/env python3
"""Сравнить три области поиска для запроса с двумя равноправными задачами."""

import argparse
import json
from pathlib import Path

from compare import rank_articles, tokens, write_json

MODES = {
    "one": "Один раздел",
    "two": "До двух разделов",
    "all": "Вся справка",
}
LIMIT = 2


def matching_collections(query: set[str], routes: list[dict]) -> list[str]:
    matches = (
        rule["collection_id"]
        for rule in routes
        if query & tokens(" ".join(rule["keywords"]))
    )
    return list(dict.fromkeys(matches))


def compare_two_tasks(base: dict, cases: list[dict]) -> dict:
    collections = {item["id"]: item["articles"] for item in base["collections"]}
    all_sections = list(collections)
    known_ids = {article["id"] for items in collections.values() for article in items}
    rows = []
    for case in cases:
        expected = [task["article_id"] for task in case["tasks"]]
        if len(expected) != 2 or len(set(expected)) != 2 or not known_ids.issuperset(expected):
            raise ValueError(f"{case['id']}: укажите две разные статьи из справки")

        query = tokens(case["query"])
        matches = matching_collections(query, base["routes"])
        scopes = {
            "one": matches[:1] or all_sections,
            "two": matches[:2] or all_sections,
            "all": all_sections,
        }
        results = {}
        for mode, sections in scopes.items():
            candidates = [article for section in sections for article in collections[section]]
            ranking = rank_articles(query, candidates)
            returned = [match["id"] for match in ranking if match["words"]][:LIMIT]
            candidate_ids = {article["id"] for article in candidates}
            results[mode] = {
                "sections": sections,
                "articles_scored": len(candidates),
                "returned": returned,
                "covered": [article for article in expected if article in returned],
                "excluded": [article for article in expected if article not in candidate_ids],
                "below_cutoff": [
                    article for article in expected
                    if article in candidate_ids and article not in returned
                ],
                "extra": [article for article in returned if article not in expected],
            }
        rows.append({**case, "matched_sections": matches, "results": results})

    totals = {}
    for mode in MODES:
        outcomes = [row["results"][mode] for row in rows]
        totals[mode] = {
            "complete": sum(len(outcome["covered"]) == 2 for outcome in outcomes),
            "covered": sum(len(outcome["covered"]) for outcome in outcomes),
            "articles_scored": sum(outcome["articles_scored"] for outcome in outcomes),
            "excluded": sum(len(outcome["excluded"]) for outcome in outcomes),
            "below_cutoff": sum(len(outcome["below_cutoff"]) for outcome in outcomes),
            "extra": sum(len(outcome["extra"]) for outcome in outcomes),
        }
    return {"limit": LIMIT, "cases": rows, "totals": totals}


def print_report(report: dict) -> None:
    def ids(values):
        return ", ".join(values) or "—"

    cases = report["cases"]
    print(f"Две задачи на запрос. Общий лимит выдачи: {report['limit']} статьи.")
    for case in cases:
        print(f"\n{case['id']}: {case['query']}")
        print(f"  Эталон: {ids(task['article_id'] for task in case['tasks'])}")
        print(f"  Сработали правила: {ids(case['matched_sections'])}")
        for mode, label in MODES.items():
            result = case["results"][mode]
            print(
                f"  {label} ({ids(result['sections'])}): {ids(result['returned'])}; "
                f"покрыто {len(result['covered'])}/2, оценок {result['articles_scored']}"
            )
            print(
                f"    Отсечены маршрутом: {ids(result['excluded'])}; "
                f"не прошли отбор: {ids(result['below_cutoff'])}; "
                f"лишние: {ids(result['extra'])}"
            )

    print("\nИтого:")
    for mode, label in MODES.items():
        total = report["totals"][mode]
        print(
            f"  {label}: полных запросов {total['complete']}/{len(cases)}, "
            f"задач {total['covered']}/{2 * len(cases)}, оценок {total['articles_scored']}; "
            f"отсечено {total['excluded']}, не прошло отбор {total['below_cutoff']}, "
            f"лишних статей {total['extra']}"
        )


def main() -> None:
    root = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", help="показать один запрос по его идентификатору")
    parser.add_argument("--dataset", type=Path, default=root / "two_tasks.json",
                        help="взять запросы и эталон из другого JSON-файла")
    parser.add_argument("--json", action="store_true", help="вывести полный отчёт в JSON")
    parser.add_argument("--output", type=Path, metavar="FILE", help="save JSON to a new UTF-8 file")
    args = parser.parse_args()
    if args.output is not None and (args.output.exists() or args.output.is_symlink()):
        parser.error(f"File already exists: {args.output}")
    base = json.loads((root / "cases.json").read_text(encoding="utf-8"))
    dataset = json.loads(args.dataset.read_text(encoding="utf-8"))
    cases = [case for case in dataset["cases"] if args.case is None or case["id"] == args.case]
    if not cases:
        parser.error(f"Нет запросов для сравнения в {args.dataset.name}")
    report = compare_two_tasks(base, cases)
    if args.json or args.output is not None:
        write_json(parser, args.output, report)
    else:
        print_report(report)


if __name__ == "__main__":
    main()
