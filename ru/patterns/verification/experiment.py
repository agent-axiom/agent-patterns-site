"""Local teaching experiment: arithmetic correction and authored editorial variants.

No model calls. The evaluator's reference labels are loaded after all outputs exist.
Run with Python 3.10+. --json prints the detailed report to standard output.
"""

import argparse
import json
import re
from decimal import Decimal, ROUND_HALF_UP, localcontext
from fractions import Fraction
from pathlib import Path

BASE = Path(__file__).resolve().parent
NUMBER = r"[+-]?\d+(?:[.,]\d+)?"
UNDEFINED = "не определено (нулевая исходная доля)"
PATTERN = re.compile(
    rf"Доля возвратов в первом месяце: (?P<before>{NUMBER})%\. "
    rf"Доля возвратов во втором месяце: (?P<after>{NUMBER})%\. "
    rf"Изменение доли: (?P<pp>{NUMBER})\s*(?P<pp_unit>п\. п\.|%\.) "
    rf"Относительное изменение: (?P<relative>{NUMBER}%|{re.escape(UNDEFINED)})\. "
    r"(?P<explanation>.+)",
    re.DOTALL,
)
FIELDS = ("before", "after", "pp", "relative", "explanation")
MODES = ("original", "arithmetic", "editorial", "control")


def load(name):
    return json.loads((BASE / name).read_text(encoding="utf-8"))


def parse(text):
    match = PATTERN.fullmatch(text)
    if match is None:
        raise ValueError("Текст не соответствует учебному шаблону. Нужна отдельная проверка")
    result = match.groupdict()
    for field in ("before", "after", "pp"):
        result[field] = Decimal(result[field].replace(",", "."))
    relative = result["relative"]
    result["relative"] = (
        None if relative == UNDEFINED else Decimal(relative[:-1].replace(",", "."))
    )
    return result


def calculate(table):
    rates = []
    for period in ("before", "after"):
        orders, returns = table[period]["orders"], table[period]["returns"]
        if type(orders) is not int or type(returns) is not int:
            raise ValueError("Числа заказов и возвратов должны быть целыми")
        if orders <= 0 or not 0 <= returns <= orders:
            raise ValueError("Нужны положительный знаменатель и допустимое число возвратов")
        rates.append(Fraction(returns, orders))
    before, after = rates
    return {
        "before": before * 100,
        "after": after * 100,
        "pp": (after - before) * 100,
        "relative": None if before == 0 else (after - before) / before * 100,
    }


def formatted(value):
    # Fractions preserve the calculation. Rounding happens only for display.
    with localcontext() as context:
        context.prec = 40
        number = Decimal(value.numerator) / Decimal(value.denominator)
        number = number.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if number == 0:
        number = abs(number)
    return format(number, "f").rstrip("0").rstrip(".")


def arithmetic_correction(record):
    claims = parse(record["draft"])
    values = calculate(record["table"])
    relative = values["relative"]
    relative_text = UNDEFINED if relative is None else formatted(relative) + "%"
    return (
        f"Доля возвратов в первом месяце: {formatted(values['before'])}%. "
        f"Доля возвратов во втором месяце: {formatted(values['after'])}%. "
        f"Изменение доли: {formatted(values['pp'])} п. п. "
        f"Относительное изменение: {relative_text}. "
        + claims["explanation"]
    )


def errors(text, annotation, mode):
    claims = parse(text)
    found = set()
    # These reference values were independently checked. Do not call calculate() here.
    for field, expected in annotation["expected"].items():
        expected = None if expected is None else Decimal(expected)
        if claims[field] != expected:
            found.add(field)
    if claims["pp_unit"] != "п. п.":
        found.add("pp")
    explanation = claims["explanation"]
    labelled = annotation["explanations"][mode]
    # Equality binds the prepared reference label to the reviewed specimen.
    # Correct answers may use different phrases with their own reference labels.
    if explanation != labelled["text"]:
        raise ValueError("Изменившаяся формулировка требует новой разметки: " + explanation)
    if not labelled["supported"]:
        found.add("explanation")
    return found


def self_check():
    zero = {"before": {"orders": 10, "returns": 0}, "after": {"orders": 10, "returns": 1}}
    assert calculate(zero)["relative"] is None
    assert calculate(zero)["pp"] == 10
    assert formatted(Fraction(1, 3)) == "0.33"
    assert formatted(Fraction(100)) == "100"
    assert formatted(Fraction(0)) == "0"
    for invalid in (
        {"before": {"orders": 0, "returns": 0}, "after": {"orders": 10, "returns": 1}},
        {"before": {"orders": 10, "returns": 11}, "after": {"orders": 10, "returns": 1}},
    ):
        try:
            calculate(invalid)
        except ValueError:
            pass
        else:
            raise AssertionError("Недопустимый знаменатель или числитель принят")
    try:
        parse("Произвольный текст за пределами шаблона")
    except ValueError:
        pass
    else:
        raise AssertionError("Неизвестный формат принят как проверенный")


def run():
    inputs = load("inputs.json")
    authored = load("editorial_revisions.json")
    saved_response = load("codex-response.json")
    ids = {record["id"] for record in inputs}
    assert len(ids) == len(inputs)
    assert ids == set(authored["revisions"])
    assert ids == set(saved_response)
    outputs = {
        record["id"]: {
            "original": record["draft"],
            "arithmetic": arithmetic_correction(record),
            "editorial": saved_response[record["id"]],
            "control": authored["revisions"][record["id"]]["text"],
        }
        for record in inputs
    }

    # Evaluation starts here. Neither correction branch receives these labels.
    labels = load("annotations.json")
    assert ids == set(labels["cases"])
    report = {
        "provenance": {
            "editorial": "Пересчёт сохранённого ответа Codex от 2026-12-03, не новая генерация.",
            "control": authored["provenance"],
        },
        "summary": {},
        "cases": {},
    }
    for mode in MODES:
        report["summary"][mode] = {
            "fully_correct": 0, "fixed": 0, "missed": 0, "introduced": 0, "errors": 0
        }
    for record in inputs:
        case_id = record["id"]
        label = labels["cases"][case_id]
        verdicts = {
            mode: errors(text, label, mode)
            for mode, text in outputs[case_id].items()
        }
        before = verdicts["original"]
        report["cases"][case_id] = {}
        for mode, after in verdicts.items():
            result = {
                "text": outputs[case_id][mode],
                "errors": sorted(after),
                "fixed": len(before - after),
                "missed": len(before & after),
                "introduced": len(after - before),
            }
            assert len(after) == result["missed"] + result["introduced"]
            assert len(before) == result["fixed"] + result["missed"]
            report["cases"][case_id][mode] = result
            summary = report["summary"][mode]
            summary["fully_correct"] += not after
            summary["errors"] += len(after)
            for metric in ("fixed", "missed", "introduced"):
                summary[metric] += result[metric]
    report["drafts"] = len(inputs)
    report["claims"] = len(inputs) * len(FIELDS)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="Вывести подробный JSON в stdout")
    parser.add_argument("--check", action="store_true", help="Проверить вспомогательные граничные случаи")
    args = parser.parse_args()
    if args.check:
        self_check()
        print("self-check: ok")
        return
    report = run()
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return
    print("mode        correct  fixed  missed  introduced  errors")
    for mode, row in report["summary"].items():
        print(
            f"{mode:11} {row['fully_correct']}/{report['drafts']}"
            f"      {row['fixed']:2}     {row['missed']:2}          {row['introduced']:2}"
            f"      {row['errors']:2}"
        )
    print(f"drafts={report['drafts']}; claims={report['claims']}; model_calls=0")


if __name__ == "__main__":
    main()
