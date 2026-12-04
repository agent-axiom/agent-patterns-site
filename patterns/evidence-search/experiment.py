"""Сравнить однократный и повторный поиск в учебном регламенте."""

import argparse
import json
from pathlib import Path

DEFAULT_DATA = Path(__file__).with_name("data.json")
SOURCE_URL = "https://agent-axiom.github.io/agent-patterns-site/patterns/evidence-search/sources.html"
MODES = {"once": "Однократный поиск", "repeat": "Повторный поиск"}
STOPS = {
    "complete": "найдены основания для всех трёх утверждений",
    "budget": "исчерпан лимит чтений",
    "exhausted": "закончились результаты поиска",
}


class Library:
    def __init__(self, docs, unavailable):
        self.index = {doc["id"]: set(doc["index"]) for doc in docs}
        self.docs = {doc["id"]: doc for doc in docs}
        self.unavailable = set(unavailable)

    def search(self, terms):
        """Выдать только адреса. При равном счёте сохраняется порядок корпуса."""
        query = set(terms)
        scores = {key: len(tags & query) for key, tags in self.index.items()}
        matches = [key for key, score in scores.items() if score > 0]
        return sorted(matches, key=scores.__getitem__, reverse=True)

    def read(self, source_id):
        if source_id in self.unavailable:
            return None
        return self.docs[source_id]


def make_claims(base, rule, day):
    claims = []
    if base:
        claims.append(
            {"key": "clock", "value": base["facts"]["clock"], "refs": [base["id"]]}
        )
    if rule:
        claims.append(
            {"key": "limit", "value": rule["facts"]["days"], "refs": [rule["id"]]}
        )
    if base and rule:
        claims.append(
            {
                "key": "allowed",
                "value": day <= rule["facts"]["days"],
                "refs": list(dict.fromkeys([base["id"], rule["id"]])),
            }
        )
    return claims


def applicable_rule(base, appendices, group):
    if base is None or group == "standard":
        return base
    locator = base["facts"]["pilot_ref"]
    return next((doc for doc in appendices if locator in doc["index"]), None)


def execute(library, *, query, edition, group, day, mode, budget, wrong_cite):
    """Стратегия получает вопрос, поисковый индекс и доступ к чтению по адресу."""
    queries = []
    reads = []
    visited = set()

    def search(terms):
        hits = library.search(terms)
        queries.append({"terms": terms, "hits": hits})
        return hits

    pending = search(query).copy()
    base = rule = None
    appendices = []
    while pending and len(reads) < budget:
        source_id = pending.pop(0)
        visited.add(source_id)
        doc = library.read(source_id)
        reads.append({"id": source_id, "available": doc is not None})
        if doc is None or doc["edition"] != edition:
            continue
        if doc["kind"] == "base":
            base = doc
        elif doc["kind"] == "appendix":
            appendices.append(doc)
        rule = applicable_rule(base, appendices, group)
        if base and rule:
            break

        if (
            base
            and group == "pilot"
            and mode == "repeat"
            and len(queries) == 1
            and len(reads) < budget
        ):
            locator = base["facts"]["pilot_ref"]
            if locator not in query:
                new_hits = search([locator])
                pending = [
                    key
                    for key in dict.fromkeys(new_hits + pending)
                    if key not in visited
                ]

    if base and rule:
        stop = "complete"
    elif len(reads) == budget:
        stop = "budget"
    else:
        stop = "exhausted"
    claims = make_claims(base, rule, day)
    if wrong_cite and stop == "complete" and group == "pilot":
        for claim in claims:
            if claim["key"] == "limit":
                claim["refs"] = [base["id"]]
    return {"queries": queries, "reads": reads, "claims": claims, "stop": stop}


def score(run, expected):
    """Сверить значения и ссылки после поиска, включая факт успешного чтения."""
    required = {
        "clock": {expected["base"]},
        "limit": {expected["rule"]},
        "allowed": {expected["base"], expected["rule"]},
    }
    sources = required["allowed"]
    opened = {read["id"] for read in run["reads"] if read["available"]}
    correct = set()
    supported = 0
    for claim in run["claims"]:
        key, value = claim["key"], claim["value"]
        if type(value) is type(expected[key]) and value == expected[key]:
            correct.add(key)
            refs = set(claim["refs"])
            if refs == required[key] and refs <= opened:
                supported += 1
    answer_correct = correct == required.keys()
    return {
        "found": len(opened & sources),
        "total_sources": len(sources),
        "supported": supported,
        "total_claims": len(run["claims"]),
        "answer_correct": answer_correct,
        "fully_grounded": answer_correct and supported == len(required),
    }


def compare(data, case_id=None, budget=2, wrong_cite=False):
    if not 1 <= budget <= 4:
        raise ValueError("Лимит чтений должен быть от 1 до 4")
    results = []
    for case in data["cases"]:
        if case_id is not None and case["id"] != case_id:
            continue
        library = Library(data["docs"], case["unavailable"])
        result = {"id": case["id"]}
        for mode in MODES:
            run = execute(
                library,
                query=case["query"],
                edition=case["edition"],
                group=case["group"],
                day=case["day"],
                mode=mode,
                budget=budget,
                wrong_cite=wrong_cite,
            )
            run["score"] = score(run, case["expected"])
            result[mode] = run
        results.append(result)
    if case_id is not None and not results:
        raise ValueError(f"В корпусе нет сценария {case_id}")
    return {"budget": budget, "wrong_cite": wrong_cite, "results": results}


def describe(claim):
    key, value = claim["key"], claim["value"]
    if key == "clock":
        label = "день закрытия отчёта (день 0)" if value == "close" else value
        return f"Начало отсчёта — {label}"
    if key == "limit":
        return f"Срок в днях — {value}"
    return "Срок соблюдён" if value else "Срок пропущен"


def print_comparison(report, cases):
    print(f"Лимит на стратегию: {report['budget']} чт.")
    for case_result in report["results"]:
        case = cases[case_result["id"]]
        print(f"\n{case['id']}. {case['title']}\n{case['question']}")
        for mode, name in MODES.items():
            run = case_result[mode]
            print(f"  {name}")
            for query in run["queries"]:
                print(
                    f"    Поиск «{' '.join(query['terms'])}» → {', '.join(query['hits']) or 'нет результатов'}"
                )
            opened = [
                r["id"] if r["available"] else f"{r['id']} (недоступен)"
                for r in run["reads"]
            ]
            print(f"    Чтения: {' → '.join(opened) or 'нет'}")
            for claim in run["claims"]:
                refs = " ".join(f"{SOURCE_URL}#{key}" for key in claim["refs"])
                print(f"    {describe(claim)} {refs}")
            if run["stop"] != "complete":
                print("    Для ответа о соблюдении срока недостаточно оснований.")
            metrics = run["score"]
            print(f"    Остановка: {STOPS[run['stop']]}.")
            print(
                f"    Обязательные источники: {metrics['found']}/{metrics['total_sources']}. "
                f"Подтверждённые утверждения: {metrics['supported']}/{metrics['total_claims']}."
            )
            print(
                f"    Полный ответ верен: {'да' if metrics['answer_correct'] else 'нет'}. "
                f"Все утверждения обоснованы в полном ответе: {'да' if metrics['fully_grounded'] else 'нет'}."
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    view = parser.add_mutually_exclusive_group()
    view.add_argument(
        "--source", metavar="ID", help="прочитать один фрагмент из локального корпуса"
    )
    view.add_argument(
        "--case", metavar="ID", help="сценарий, например E2 (по умолчанию все)"
    )
    parser.add_argument(
        "--budget",
        type=int,
        choices=range(1, 5),
        default=2,
        help="лимит чтений (по умолчанию 2)",
    )
    parser.add_argument(
        "--wrong-cite",
        action="store_true",
        help="подменить ссылку у срока для пилотной группы",
    )
    parser.add_argument(
        "--data", type=Path, default=DEFAULT_DATA, help="файл регламента и сценариев"
    )
    parser.add_argument(
        "--json", action="store_true", help="вывести трассы и оценки в JSON"
    )
    args = parser.parse_args()
    try:
        data = json.loads(args.data.read_text(encoding="utf-8"))
        if args.source is not None:
            source = next(
                (doc for doc in data["docs"] if doc["id"] == args.source), None
            )
            if source is None:
                raise ValueError(f"В корпусе нет источника {args.source}")
            if args.json:
                print(json.dumps(source, indent=2, ensure_ascii=False))
            else:
                print(f"{source['id']} · {source['title']} ({source['edition']})")
                print(source["text"])
            return
        report = compare(data, args.case, args.budget, args.wrong_cite)
    except (OSError, KeyError, ValueError) as error:
        parser.error(str(error))
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print_comparison(report, {case["id"]: case for case in data["cases"]})


if __name__ == "__main__":
    main()
