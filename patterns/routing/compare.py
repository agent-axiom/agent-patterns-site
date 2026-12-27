#!/usr/bin/env python3
"""Compare a full scan and deterministic routing on a small teaching dataset."""

import argparse
import json
import re
from pathlib import Path


def tokens(text: str) -> set[str]:
    """Keep whole words; no stemming, model, embeddings, or stop-word removal."""
    return set(re.findall(r"[\w]+", text.casefold().replace("ё", "е")))


def rank_articles(query: set[str], articles: list[dict]) -> list[dict]:
    """Rank by unique shared words, breaking ties by article ID."""
    ranking = [
        {
            "id": article["id"],
            "words": sorted(query & tokens(article["title"] + " " + article["body"])),
        }
        for article in articles
    ]
    return sorted(ranking, key=lambda match: (-len(match["words"]), match["id"]))


def search(query: set[str], articles: list[dict]) -> dict:
    """Use the same overlap score and ID tie-break in both search modes."""
    ranked = rank_articles(query, articles)
    score = len(ranked[0]["words"]) if ranked else 0
    article_id = ranked[0]["id"] if score else None
    return {
        "article_id": article_id,
        "overlap": score,
        "articles_scored": len(articles),
    }


def choose_collection(query: set[str], routes: list[dict]) -> tuple[str | None, int]:
    """First matching rule wins. No rule means a full-scan fallback."""
    for checked, rule in enumerate(routes, start=1):
        keywords = tokens(" ".join(rule["keywords"]))
        if query & keywords:
            return rule["collection_id"], checked
    return None, len(routes)


def compare(data: dict) -> dict:
    collections = {item["id"]: item["articles"] for item in data["collections"]}
    all_articles = [
        article for articles in collections.values() for article in articles
    ]
    rows = []
    for case in data["cases"]:
        query = tokens(case["query"])
        collection_id, rules_checked = choose_collection(query, data["routes"])
        selected = all_articles if collection_id is None else collections[collection_id]
        baseline = search(query, all_articles)
        routed = search(query, selected)
        for result in (baseline, routed):
            result["matches_expected"] = (
                result["article_id"] == case["expected_article_id"]
            )
        rows.append(
            {
                **case,
                "route": collection_id,
                "rules_checked": rules_checked,
                "baseline": baseline,
                "routed": routed,
            }
        )
    totals = {
        mode: {
            "articles_scored": sum(row[mode]["articles_scored"] for row in rows),
            "matches_expected": sum(row[mode]["matches_expected"] for row in rows),
        }
        for mode in ("baseline", "routed")
    }
    totals["rules_checked"] = sum(row["rules_checked"] for row in rows)
    return {"description": data["description"], "cases": rows, "totals": totals}


def print_report(report: dict) -> None:
    print(report["description"])
    for row in report["cases"]:
        print(f"\n{row['id']}: {row['query']}")
        print(f"  Ожидаемая статья: {row['expected_article_id']}")
        print(f"  Маршрут: {row['route'] or 'все коллекции (резервный путь)'}")
        print(f"  Проверено правил: {row['rules_checked']}")
        for mode, label in (
            ("baseline", "Без маршрутизации"),
            ("routed", "С маршрутизацией"),
        ):
            result = row[mode]
            outcome = "совпадение" if result["matches_expected"] else "промах"
            print(
                f"  {label}: {result['article_id'] or 'ничего не найдено'}; "
                f"оценено статей: {result['articles_scored']}; "
                f"общих слов: {result['overlap']}; {outcome}"
            )
    print("\nИтого на этих учебных примерах:")
    for mode, label in (
        ("baseline", "Без маршрутизации"),
        ("routed", "С маршрутизацией"),
    ):
        total = report["totals"][mode]
        print(
            f"  {label}: оценено статей {total['articles_scored']}; "
            f"совпадений с разметкой {total['matches_expected']}/{len(report['cases'])}"
        )
    print(f"  Дополнительно проверено правил: {report['totals']['rules_checked']}")
    print(
        "Это подсчёт операций и совпадений на ручных примерах, "
        "не замер скорости или качества LLM."
    )


def write_json(parser, path, value):
    text = json.dumps(value, ensure_ascii=False, indent=2)
    if path is None:
        try:
            print(text)
        except UnicodeEncodeError:
            print(json.dumps(value, ensure_ascii=True, indent=2))
        return
    try:
        with path.open("x", encoding="utf-8") as output:
            output.write(text + "\n")
    except (OSError, UnicodeError) as exc:
        parser.error(str(exc))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--json", action="store_true", help="print the complete report as JSON"
    )
    args = parser.parse_args()
    data = json.loads(
        Path(__file__).with_name("cases.json").read_text(encoding="utf-8")
    )
    report = compare(data)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print_report(report)


if __name__ == "__main__":
    main()
