"""Сравнить однократный и повторный поиск в учебном регламенте."""

import argparse
import json
from pathlib import Path

DEFAULT_DATA = Path(__file__).with_name("data.json")
SITE = "https://agent-axiom.github.io/agent-patterns-site/"
MODE_LABELS = {
    "ru": {"once": "Однократный поиск", "repeat": "Повторный поиск"},
    "en": {"once": "Single search", "repeat": "Follow-up search"},
}
STOPS = {
    "ru": {
        "complete": "найдены основания для всех трёх утверждений",
        "budget": "исчерпан лимит чтений",
        "exhausted": "закончились результаты поиска",
    },
    "en": {
        "complete": "all three claims have evidence",
        "budget": "read budget exhausted",
        "exhausted": "no more search results",
    },
}


def source_page(lang):
    prefix = "ru/" if lang == "ru" else ""
    return f"{SITE}{prefix}patterns/evidence-search/sources.html"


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
    if type(day) is not int or day < 0:
        raise ValueError("Поле day должно содержать целое неотрицательное число")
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
    seen = set()
    correct = set()
    supported = 0
    for claim in run["claims"]:
        key = claim.get("key")
        if not isinstance(key, str) or key not in required or key in seen:
            raise ValueError(f"Неизвестный или повторный ключ утверждения: {key}")
        seen.add(key)
        value = claim["value"]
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
        for mode in ("once", "repeat"):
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


def describe(claim, lang="ru"):
    key, value = claim["key"], claim["value"]
    ru = lang == "ru"
    if key == "clock":
        if value == "close":
            value = "день закрытия отчёта (день 0)" if ru else "report closing day (day 0)"
        return f"Начало отсчёта — {value}" if ru else f"Counting starts on the {value}"
    if key == "limit":
        return f"Срок в днях — {value}" if ru else f"Deadline in days — {value}"
    if ru:
        return "Срок соблюдён" if value else "Срок пропущен"
    return "Within the deadline" if value else "Deadline missed"


def print_comparison(report, cases, lang="ru"):
    ru = lang == "ru"
    page = source_page(lang)
    yes, no = ("да", "нет") if ru else ("yes", "no")
    unavailable = "недоступен" if ru else "unavailable"
    budget = report["budget"]
    print(f"Лимит на стратегию: {budget} чт." if ru else f"Read budget per strategy: {budget}")
    for case_result in report["results"]:
        case_id = case_result["id"]
        case = cases[case_id]
        print(f"\n{case_id}. {case['title']}\n{case['question']}")
        for mode, label in MODE_LABELS[lang].items():
            run = case_result[mode]
            print(f"  {label}")
            for query in run["queries"]:
                terms = " ".join(query["terms"])
                hits = ", ".join(query["hits"]) or ("нет результатов" if ru else "no matches")
                label = f"Поиск «{terms}»" if ru else f"Query “{terms}”"
                print(f"    {label} → {hits}")
            opened = [
                r["id"] if r["available"] else f"{r['id']} ({unavailable})"
                for r in run["reads"]
            ]
            reads = " → ".join(opened) or ("нет" if ru else "none")
            print(f"    Чтения: {reads}" if ru else f"    Reads: {reads}")
            for claim in run["claims"]:
                refs = " ".join(f"{page}#{key}" for key in claim["refs"])
                print(f"    {describe(claim, lang)} {refs}")
            if run["stop"] != "complete":
                print("    Для ответа о соблюдении срока недостаточно оснований." if ru else
                      "    Insufficient evidence to determine whether the request was in time.")
            metrics = run["score"]
            stop = STOPS[lang][run["stop"]]
            sources = f"{metrics['found']}/{metrics['total_sources']}"
            claims = f"{metrics['supported']}/{metrics['total_claims']}"
            correct = yes if metrics["answer_correct"] else no
            grounded = yes if metrics["fully_grounded"] else no
            if ru:
                print(f"    Остановка: {stop}.")
                print(f"    Обязательные источники: {sources}. Подтверждённые утверждения: {claims}.")
                print(f"    Полный ответ верен: {correct}. Все утверждения обоснованы в полном ответе: {grounded}.")
            else:
                print(f"    Stopped: {stop}.")
                print(f"    Required sources: {sources}. Supported claims: {claims}.")
                print(f"    Complete answer correct: {correct}. Complete answer fully supported: {grounded}.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lang", choices=("ru", "en"), default="ru",
                        help="язык вывода и ссылок / output and citation language (default: ru)")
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
        english = data.get("english", {}) if args.lang == "en" else {}
        if args.source is not None:
            source = next(
                (doc for doc in data["docs"] if doc["id"] == args.source), None
            )
            if source is None:
                raise ValueError(f"В корпусе нет источника {args.source}")
            if args.json:
                print(json.dumps(source, indent=2, ensure_ascii=False))
            else:
                passage = english.get("docs", {}).get(args.source, source)
                print(f"{source['id']} · {passage['title']} ({source['edition']})")
                print(passage["text"])
            return
        report = compare(data, args.case, args.budget, args.wrong_cite)
    except (OSError, KeyError, ValueError) as error:
        parser.error(str(error))
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        cases = {case["id"]: case for case in data["cases"]}
        cases.update(english.get("cases", {}))
        print_comparison(report, cases, args.lang)


if __name__ == "__main__":
    main()
