"""Сравнить цельный запрос и два подзапроса при одном бюджете оценок."""

import argparse
import json
from pathlib import Path

from compare import rank_articles, tokens

LIMIT = 2
LABELS = {
    "whole": "Цельный запрос",
    "split": "Два подзапроса",
    "split_with_scope": "Два подзапроса с общим условием",
}


def rank_pass(query, section, candidates, limit):
    ranking = rank_articles(tokens(query), candidates)
    returned = [match["id"] for match in ranking if match["words"]][:limit]
    return {"query": query, "section": section, "ranking": ranking, "returned": returned}


def carry_scope(query, scope):
    if scope.casefold() in query.casefold():
        return query
    core = query.rstrip(" .?!")
    return f"{core} {scope}{query[len(core):]}"


def evaluate(steps, expected):
    returned = [article for step in steps for article in step["returned"]]
    return {
        "steps": steps,
        "articles_scored": sum(len(step["ranking"]) for step in steps),
        "returned": returned,
        "covered": [article for article in expected if article in returned],
        "missed": [article for article in expected if article not in returned],
    }


def compare_split(dataset):
    sections = dataset["sections"]
    article_ids = {name: {article["id"] for article in items} for name, items in sections.items()}
    all_articles = [article for items in sections.values() for article in items]
    budget = len(all_articles)
    if len(sections) != LIMIT or not all(sections.values()):
        raise ValueError("Нужны два непустых раздела.")
    if len({article["id"] for article in all_articles}) != budget:
        raise ValueError("Идентификаторы статей должны быть уникальны.")

    cases = []
    for case in dataset["cases"]:
        tasks = case["tasks"]
        if len(tasks) != LIMIT or {task["section"] for task in tasks} != sections.keys():
            raise ValueError(f"{case['id']}: нужна ровно одна задача на раздел.")

        whole = [rank_pass(case["query"], None, all_articles, LIMIT)]
        split = [
            rank_pass(task["query"], task["section"], sections[task["section"]], 1)
            for task in tasks
        ]
        modes = {"whole": whole, "split": split}
        scope = case.get("shared_scope")
        if scope:
            modes["split_with_scope"] = [
                rank_pass(carry_scope(task["query"], scope), task["section"], sections[task["section"]], 1)
                for task in tasks
            ]

        expected = [task["expected_article_id"] for task in tasks]
        if any(task["expected_article_id"] not in article_ids[task["section"]] for task in tasks):
            raise ValueError(f"{case['id']}: эталонная статья должна быть в разделе задачи.")
        cases.append({
            "id": case["id"],
            "expected": expected,
            "results": {mode: evaluate(steps, expected) for mode, steps in modes.items()},
        })
    return {"budget": budget, "limit": LIMIT, "cases": cases}


def print_report(report):
    print(f"Бюджет на режим: {report['budget']} оценок. Лимит выдачи: {report['limit']} статьи.")
    for case in report["cases"]:
        print(f"\n{case['id']}. Эталон: {', '.join(case['expected'])}.")
        for mode, result in case["results"].items():
            print(f"  {LABELS[mode]}:")
            for step in result["steps"]:
                section = step["section"] or "оба раздела"
                scored = ", ".join(
                    f"{match['id']}={len(match['words'])}" for match in step["ranking"]
                )
                print(f"    [{section}] {step['query']} → {scored}")
            returned = ", ".join(result["returned"]) or "пусто"
            missed = ", ".join(result["missed"]) or "нет"
            print(f"    Выдача: {returned}. Покрыто: {len(result['covered'])}/2. "
                  f"Пропущено: {missed}. Оценок: {result['articles_scored']}.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", help="показать один запрос по его коду")
    parser.add_argument(
        "--dataset", type=Path, default=Path(__file__).with_name("split_cases.json"),
        help="загрузить другой учебный набор",
    )
    parser.add_argument("--json", action="store_true", help="вывести полный отчёт в JSON")
    args = parser.parse_args()
    dataset = json.loads(args.dataset.read_text(encoding="utf-8"))
    if args.case is not None:
        dataset["cases"] = [case for case in dataset["cases"] if case["id"] == args.case]
    if not dataset["cases"]:
        parser.error(f"Нет подходящих запросов в {args.dataset.name}")
    report = compare_split(dataset)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print_report(report)


if __name__ == "__main__":
    main()
