"""Сравнить две политики правки на редакциях, подготовленных авторами."""

import argparse
import json
from decimal import Decimal
from pathlib import Path

from experiment import FIELDS, parse

BASE = Path(__file__).resolve().parent
NUMBERS = FIELDS[:-1]
MODES = {"full": "Свободная редакция", "scoped": "Только объяснение"}
CLAIMS = {
    "before": "доля в первом месяце",
    "after": "доля во втором месяце",
    "pp": "разница долей",
    "relative": "относительный рост",
    "packaging": "вклад упаковки и его основание",
    "supplier": "неподтверждённая вина поставщика",
}


def source_ids_for(edit, sources):
    ids = edit["source_ids"]
    if (
        not isinstance(ids, list)
        or not ids
        or any(not isinstance(key, str) or key not in sources for key in ids)
        or len(set(ids)) != len(ids)
    ):
        raise ValueError("Нужен список разных идентификаторов доступных источников.")
    return ids


def apply_full(edit, sources):
    if not isinstance(edit, dict) or set(edit) != {"text", "source_ids"}:
        raise ValueError("Свободная редакция должна вернуть текст и список источников.")
    if not isinstance(edit["text"], str):
        raise ValueError("Нужен текст сводки.")
    parse(edit["text"])
    return {"text": edit["text"], "source_ids": source_ids_for(edit, sources)}


def apply_scoped(draft, edit, sources):
    if not isinstance(edit, dict) or set(edit) != {"explanation", "source_ids"}:
        raise ValueError("Разрешена только замена объяснения и списка источников.")
    explanation = edit["explanation"]
    if not isinstance(explanation, str) or not explanation.strip():
        raise ValueError("Нужно непустое объяснение.")
    source_ids = source_ids_for(edit, sources)
    original = parse(draft["text"])
    numeric_prefix = draft["text"].removesuffix(original["explanation"])
    return {"text": numeric_prefix + explanation.strip(), "source_ids": source_ids}


def run_edits(dataset):
    draft, sources = dataset["draft"], dataset.get("sources")
    if not isinstance(sources, dict):
        raise ValueError("Нужен набор документов в поле sources.")
    parse(draft["text"])
    cases = []
    for case in dataset["cases"]:
        results = {}
        for mode in MODES:
            try:
                response = (
                    apply_full(case[mode], sources)
                    if mode == "full"
                    else apply_scoped(draft, case[mode], sources)
                )
            except ValueError as exc:
                results[mode] = {"applied": False, "response": draft, "reason": str(exc)}
            else:
                results[mode] = {"applied": True, "response": response}
        cases.append({"id": case["id"], "results": results})
    return {"draft": draft, "sources": sources, "cases": cases}


def grade(response, reference):
    claims = parse(response["text"])
    expected = reference["expected"]
    errors = [
        field for field in NUMBERS
        if claims[field] != Decimal(expected[field])
        or (field == "pp" and claims["pp_unit"] != expected["pp_unit"])
    ]
    label = next(
        (item for item in reference["explanations"] if item["text"] == claims["explanation"]),
        None,
    )
    if label is None:
        raise ValueError("Для новой формулировки нужна отдельная авторская разметка.")

    reason = label["reason"]
    if not label["packaging"]:
        errors.append("packaging")
    elif reference["packaging_source"] not in response["source_ids"]:
        errors.append("packaging")
        reason += " В списке источников нет журнала с разбивкой."
    if label["supplier"]:
        errors.append("supplier")
    return {"errors": errors, "reason": reason}


def check_sources(sources, reference):
    if sources != reference.get("sources"):
        raise ValueError("Источники изменились. Для этих версий документов нужна новая разметка.")


def evaluate(report, reference):
    check_sources(report["sources"], reference)
    draft_grade = grade(report["draft"], reference)
    before = set(draft_grade["errors"])
    for case in report["cases"]:
        for result in case["results"].values():
            after_grade = grade(result["response"], reference)
            after = set(after_grade["errors"])
            result.update(
                assessment=after_grade,
                fixed=sorted(before - after),
                missed=sorted(before & after),
                introduced=sorted(after - before),
            )
    return {**report, "draft_grade": draft_grade}


def print_report(report):
    def names(fields):
        return ", ".join(CLAIMS[field] for field in fields) or "нет"

    print("Исходный текст:", report["draft"]["text"])
    print("Исходные ошибки:", names(report["draft_grade"]["errors"]))
    for case in report["cases"]:
        print(f"\n{case['id']}")
        for mode, result in case["results"].items():
            outcome = "применена" if result["applied"] else "отклонена"
            print(f"  {MODES[mode]}: {outcome}.")
            if not result["applied"]:
                print(f"    Причина отказа: {result['reason']}")
            print(f"    {result['response']['text']}")
            print(f"    Источники: {', '.join(result['response']['source_ids'])}.")
            print(f"    Исправлено: {names(result['fixed'])}. "
                  f"Пропущено: {names(result['missed'])}. Внесено: {names(result['introduced'])}.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", help="показать один случай по коду")
    parser.add_argument(
        "--dataset", type=Path, default=BASE / "revision_cases.json",
        help="взять черновик и варианты правок из другого JSON",
    )
    parser.add_argument("--json", action="store_true", help="напечатать отчёт в JSON")
    args = parser.parse_args()
    dataset = json.loads(args.dataset.read_text(encoding="utf-8"))
    if args.case is not None:
        dataset["cases"] = [case for case in dataset["cases"] if case["id"] == args.case]
    if not dataset["cases"]:
        parser.error(f"Нет подходящих случаев в {args.dataset.name}")

    try:
        edited = run_edits(dataset)
        reference = json.loads((BASE / "revision_annotations.json").read_text(encoding="utf-8"))
        report = evaluate(edited, reference)
    except ValueError as exc:
        parser.error(str(exc))
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print_report(report)


if __name__ == "__main__":
    main()
