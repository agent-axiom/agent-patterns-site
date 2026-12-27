#!/usr/bin/env python3
"""Compare three routing policies on the fixed, author-written extra cases."""

import argparse
import json
from pathlib import Path

from compare import choose_collection, rank_articles, search, tokens, write_json

MODES = {
    "full": "Вся база",
    "first_rule": "Первое правило",
    "ambiguity_fallback": "Общий поиск при неоднозначности",
}
GROUPS = {
    "negation": "Отрицания",
    "synonym": "Синонимы и переформулировки",
    "two_topics": "Две темы",
}


def choose_unambiguous(
    query: set[str], routes: list[dict]
) -> tuple[str | None, str, int]:
    matches = [
        rule["collection_id"]
        for rule in routes
        if query & tokens(" ".join(rule["keywords"]))
    ]
    if len(matches) == 1:
        return matches[0], "single", len(routes)
    reason = "unknown" if not matches else "ambiguous"
    return None, reason, len(routes)


def run_case(case: dict, collections: dict, routes: list[dict]) -> dict:
    query = tokens(case["query"])
    all_articles = [article for items in collections.values() for article in items]
    first, first_checks = choose_collection(query, routes)
    decisions = {
        "full": (None, "full", 0),
        "first_rule": (
            first,
            "first_match" if first is not None else "unknown",
            first_checks,
        ),
        "ambiguity_fallback": choose_unambiguous(query, routes),
    }
    results = {}
    for mode, (collection_id, reason, checks) in decisions.items():
        selected = all_articles if collection_id is None else collections[collection_id]
        result = search(query, selected)
        result.update(
            route=collection_id,
            route_reason=reason,
            rules_checked=checks,
            matches_expected=result["article_id"] == case["expected_article_id"],
            expected_in_candidates=any(
                article["id"] == case["expected_article_id"] for article in selected
            ),
        )
        results[mode] = result
    return {**case, "results": results}


def summarize(rows: list[dict], mode: str) -> dict:
    outcomes = [row["results"][mode] for row in rows]
    correct = sum(result["matches_expected"] for result in outcomes)
    unknown = sum(result["route_reason"] == "unknown" for result in outcomes)
    ambiguous = sum(result["route_reason"] == "ambiguous" for result in outcomes)
    return {
        "queries": len(rows),
        "correct": correct,
        "accuracy": correct / len(rows) if rows else 0,
        "articles_scored": sum(result["articles_scored"] for result in outcomes),
        "rules_checked": sum(result["rules_checked"] for result in outcomes),
        "fallbacks": unknown + ambiguous,
        "unknown_fallbacks": unknown,
        "ambiguity_fallbacks": ambiguous,
        "expected_excluded": sum(
            not result["expected_in_candidates"] for result in outcomes
        ),
    }


def compare_three(base: dict, dataset: dict) -> dict:
    collections = {item["id"]: item["articles"] for item in base["collections"]}
    article_ids = {article["id"] for items in collections.values() for article in items}
    case_ids = [case["id"] for case in dataset["cases"]]
    if not case_ids or len(case_ids) != len(set(case_ids)):
        raise ValueError("The dataset must contain cases with unique IDs")
    for case in dataset["cases"]:
        if (
            case["expected_article_id"] not in article_ids
            or case["group"] not in GROUPS
        ):
            raise ValueError(f"Unknown expected article or group in case {case['id']}")
    rows = [run_case(case, collections, base["routes"]) for case in dataset["cases"]]
    groups = {
        group: {
            mode: summarize([row for row in rows if row["group"] == group], mode)
            for mode in MODES
        }
        for group in GROUPS
    }
    return {
        "dataset_version": dataset["version"],
        "description": dataset["description"],
        "labeling_rule": dataset["labeling_rule"],
        "cases": rows,
        "totals": {mode: summarize(rows, mode) for mode in MODES},
        "groups": groups,
    }


def browser_cases(base: dict, report: dict) -> dict:
    """Trace the decisions in the report against the same dictionaries and articles."""
    articles = [a for collection in base["collections"] for a in collection["articles"]]
    dictionaries = [tokens(" ".join(rule["keywords"])) for rule in base["routes"]]
    cases = []
    for case in report["cases"]:
        query = tokens(case["query"])
        cases.append(
            {
                **case,
                "rule_matches": [sorted(query & words) for words in dictionaries],
                "ranking": rank_articles(query, articles),
            }
        )
    return {"collections": base["collections"], "routes": base["routes"], "cases": cases}


def print_report(report: dict) -> None:
    print(report["description"])
    print(report["labeling_rule"])
    for row in report["cases"]:
        print(f"\n{row['id']}: {row['query']}")
        print(f"  Ожидается: {row['expected_article_id']}")
        for mode, label in MODES.items():
            result = row["results"][mode]
            verdict = "верно" if result["matches_expected"] else "промах"
            print(
                f"  {label}: {result['article_id'] or 'пусто'}; {verdict}; "
                f"оценок {result['articles_scored']}; "
                f"маршрут {result['route'] or 'все'} ({result['route_reason']})"
            )
    print("\nИтого:")
    for mode, label in MODES.items():
        total = report["totals"][mode]
        print(
            f"  {label}: верно {total['correct']}/{total['queries']} "
            f"({total['accuracy']:.1%}); оценок {total['articles_scored']}; "
            f"проверок правил {total['rules_checked']}; "
            f"возвратов {total['fallbacks']}; "
            f"нужная статья исключена {total['expected_excluded']} раз"
        )
    print("\nВерно по группам (вся база / первое правило / неоднозначность):")
    for group, label in GROUPS.items():
        counts = [
            f"{report['groups'][group][mode]['correct']}/"
            f"{report['groups'][group][mode]['queries']}"
            for mode in MODES
        ]
        print(f"  {label}: {' / '.join(counts)}")
    print(
        "\nПодсчёт на учебных данных; время, деньги и качество моделей не измеряются."
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--json", action="store_true", help="вывести полный отчёт в JSON")
    output.add_argument("--browser-json", action="store_true", help="вывести данные для опыта в браузере")
    parser.add_argument("--output", type=Path, metavar="FILE", help="save JSON to a new UTF-8 file")
    args = parser.parse_args()
    if args.output is not None and (args.output.exists() or args.output.is_symlink()):
        parser.error(f"File already exists: {args.output}")
    if args.browser_json and args.output is not None:
        parser.error("--browser-json writes to stdout only")
    root = Path(__file__).resolve().parent
    base = json.loads((root / "cases.json").read_text(encoding="utf-8"))
    dataset = json.loads((root / "extra_cases.json").read_text(encoding="utf-8"))
    report = compare_three(base, dataset)
    if args.browser_json:
        print(json.dumps(browser_cases(base, report), ensure_ascii=False, separators=(",", ":")))
    elif args.json or args.output is not None:
        write_json(parser, args.output, report)
    else:
        print_report(report)


if __name__ == "__main__":
    main()
