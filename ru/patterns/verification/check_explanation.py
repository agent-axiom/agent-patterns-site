"""Проверка одного утверждения о росте доли возвратов по реестру причин."""

import argparse
import json
from fractions import Fraction
from pathlib import Path

from experiment import FIELDS, arithmetic_correction, calculate, formatted, parse

CLAIM = "Весь рост доли возвратов пришёлся на категорию «повреждение упаковки»."
PERIODS = ("before", "after")
LABELS = {
    "supported": "подтверждено",
    "unsubstantiated": "не подтверждено",
    "contradicted": "противоречит данным",
}
EDITS = {"keep": "сохранить", "qualify": "оговорить", "correct": "исправить"}
REASONS = {
    "missing": "разбивки по причинам нет",
    "scope": "источник относится к другой группе заказов или периоду",
    "partial": "источник не охватывает все возвраты",
    "totals": "поля реестра недопустимы или его итоги не сходятся со сводкой",
    "breakdown": "полная разбивка сверена со сводкой",
    "no_growth": "доля возвратов не выросла",
}


def category_change(table, source, category):
    before, after = (
        Fraction(source[period][category], table[period]["orders"])
        for period in PERIODS
    )
    return (after - before) * 100


def assess(table, cohort, source):
    """Check a fixed claim against a complete, comparable partition of returns."""
    change = calculate(table)["pp"]
    if change <= 0:
        return {"status": "contradicted", "reason": "no_growth"}
    if source is None:
        return {"status": "unsubstantiated", "reason": "missing"}
    if source["cohort"] != cohort:
        return {"status": "unsubstantiated", "reason": "scope"}
    if source["complete"] is not True:
        return {"status": "unsubstantiated", "reason": "partial"}

    for period in PERIODS:
        counts = [source[period].get(key) for key in ("packaging", "other")]
        if (
            any(type(n) is not int or n < 0 for n in counts)
            or sum(counts) != table[period]["returns"]
        ):
            return {"status": "unsubstantiated", "reason": "totals"}

    packaging_pp = category_change(table, source, "packaging")
    other_pp = category_change(table, source, "other")
    return {
        "status": "supported" if packaging_pp == change else "contradicted",
        "reason": "breakdown",
        "packaging_pp": packaging_pp,
        "other_pp": other_pp,
    }


def signed_pp(value):
    return ("+" if value > 0 else "") + formatted(value).replace(".", ",")


def revise(assessment):
    status = assessment["status"]
    if status == "supported":
        return "keep", CLAIM
    if status == "unsubstantiated":
        return "qualify", "По имеющимся данным вклад повреждений упаковки установить нельзя."
    if assessment["reason"] == "no_growth":
        return "correct", "Доля возвратов за эти два месяца не выросла."
    packaging = signed_pp(assessment["packaging_pp"])
    other = signed_pp(assessment["other_pp"])
    return (
        "correct",
        f"Вклад возвратов из-за повреждения упаковки изменился на {packaging} п. п., "
        f"а вклад возвратов по другим причинам — на {other} п. п.",
    )


def compare(record, cases):
    original = parse(record["draft"])
    if original["explanation"] != CLAIM:
        raise ValueError("Этот пример проверяет только утверждение из константы CLAIM.")
    arithmetic = parse(arithmetic_correction(record))
    rows = []
    for case in cases:
        source = case["source"]
        result = assess(record["table"], record["cohort"], source)
        edit, explanation = revise(result)
        if result["reason"] == "breakdown":
            for key in ("packaging_pp", "other_pp"):
                result[key] = signed_pp(result[key])
        rows.append({
            "id": case["id"],
            "source": source["id"] if source is not None else None,
            **result,
            "edit": edit,
            "explanation": explanation,
        })
    numbers = {
        field: None if arithmetic[field] is None else str(arithmetic[field])
        for field in FIELDS[:-1]
    }
    return {
        "draft_claim": original["explanation"],
        "numbers": numbers,
        "numeric_fields_changed": [
            field for field in (*FIELDS[:-1], "pp_unit") if original[field] != arithmetic[field]
        ],
        "arithmetic_claim_unchanged": original["explanation"] == arithmetic["explanation"],
        "cases": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", help="показать один случай по его коду")
    parser.add_argument("--dataset", type=Path, default=Path(__file__).with_name("source_cases.json"),
                        help="взять сводку и источники из другого JSON-файла")
    parser.add_argument("--json", action="store_true", help="напечатать отчёт в JSON")
    args = parser.parse_args()
    dataset = json.loads(args.dataset.read_text(encoding="utf-8"))
    cases = [row for row in dataset["cases"] if args.case is None or row["id"] == args.case]
    if not cases:
        parser.error(f"Нет подходящих случаев в {args.dataset.name}")
    report = compare(dataset["record"], cases)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return
    print(report["draft_claim"])
    nums = report["numbers"]
    relative = "не определено" if nums["relative"] is None else f"{nums['relative']}%"
    print(f"Пересчёт: {nums['before']}% → {nums['after']}%, "
          f"{nums['pp']} п. п., относительное изменение {relative}.")
    changed = ", ".join(report["numeric_fields_changed"]) or "нет"
    print(f"Числовые правки: {changed}. Пересчёт оставил объяснение в черновике.")
    for row in report["cases"]:
        print(f"\n{row['id']} ({row['source'] or 'без источника'}): "
              f"{LABELS[row['status']]} — {REASONS[row['reason']]}.")
        if row["reason"] == "breakdown":
            print(f"  Вклад упаковки: {row['packaging_pp']} п. п. "
                  f"Вклад прочих причин: {row['other_pp']} п. п.")
        print(f"  Правка ({EDITS[row['edit']]}): {row['explanation']}")


if __name__ == "__main__":
    main()
