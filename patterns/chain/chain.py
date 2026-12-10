#!/usr/bin/env python3
"""Replay direct and extraction outputs; validate fields and prepare a review reply."""

import argparse
import json
import sys
from pathlib import Path

FIELDS = ("layout", "size", "copies")
LABELS = {"layout": "макет", "size": "формат", "copies": "тираж"}


def unique_object(pairs: list[tuple]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Повторяющееся поле JSON: {key}")
        result[key] = value
    return result


def reject_constant(value: str) -> None:
    raise ValueError(f"Недопустимая константа JSON: {value}")


def parse_json(raw: str):
    return json.loads(
        raw, object_pairs_hook=unique_object, parse_constant=reject_constant
    )


def read_object(path: Path) -> dict:
    data = parse_json(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path.name}: ожидается объект JSON")
    return data


def check_policy(policy: dict) -> None:
    if set(policy) != {"layouts", "sizes", "min_copies", "max_copies"}:
        raise ValueError("policy.json: нужны layouts, sizes, min_copies, max_copies")
    for name in ("layouts", "sizes"):
        values = policy[name]
        if (
            not isinstance(values, list)
            or not values
            or any(not isinstance(value, str) or not value.strip() for value in values)
        ):
            raise ValueError(f"policy.json/{name}: нужен непустой список строк")
        if len(values) != len(set(values)):
            raise ValueError(f"policy.json/{name}: повторяющиеся значения")
    low, high = policy["min_copies"], policy["max_copies"]
    if type(low) is not int or type(high) is not int or not 1 <= low <= high:
        raise ValueError(
            "policy.json: нужен положительный целочисленный диапазон тиража"
        )


def build_prompt(root: Path, branch: str, request: str, policy: dict) -> str:
    if branch not in ("direct", "extract"):
        raise ValueError("Ветка промпта должна быть direct или extract")
    check_policy(policy)
    template = (root / f"{branch}.txt").read_text(encoding="utf-8").rstrip("\r\n")
    policy_text = (root / "policy.txt").read_text(encoding="utf-8").rstrip("\r\n")
    for name in ("layouts", "sizes", "min_copies", "max_copies"):
        token = "{" + name + "}"
        if token not in policy_text:
            raise ValueError(f"В policy.txt нужна подстановка {token}")
        value = (
            " или ".join(policy[name])
            if name in ("layouts", "sizes")
            else str(policy[name])
        )
        policy_text = policy_text.replace(token, value)
    if not all(token in template for token in ("{policy}", "{request}")):
        raise ValueError("В шаблоне нужны {policy} и {request}")
    return template.replace("{policy}", policy_text).replace(
        "{request}", request.rstrip("\r\n")
    )


def quantity_problem(copies: object, policy: dict) -> str | None:
    if type(copies) is not int:
        return "Нужен целочисленный тираж; bool, строка и null не подходят"
    if not policy["min_copies"] <= copies <= policy["max_copies"]:
        return f"Допустим тираж от {policy['min_copies']} до {policy['max_copies']}"
    return None


def validation_result(problems: dict) -> dict:
    return {
        "decision": "needs_clarification" if problems else "ready_for_review",
        "problems": problems,
        "requested_fields": [field for field in FIELDS if field in problems],
    }


def validate_fields(fields: dict, policy: dict) -> dict:
    problems = {}
    for field, catalogue in (("layout", "layouts"), ("size", "sizes")):
        if not isinstance(fields[field], str) or fields[field] not in policy[catalogue]:
            problems[field] = f"Нужно одно значение из {policy[catalogue]}"
    problem = quantity_problem(fields["copies"], policy)
    if problem is not None:
        problems["copies"] = problem
    return validation_result(problems)


def render_reply(fields: dict, validation: dict) -> str:
    if validation["requested_fields"]:
        names = ", ".join(LABELS[field] for field in validation["requested_fields"])
        return f"Уточните: {names}."
    return (
        f"К проверке: макет {fields['layout']}, формат {fields['size']}, "
        f"тираж {fields['copies']} экз."
    )


def matches(text: str | None, expected: str) -> bool:
    return text is not None and " ".join(text.split()) == " ".join(expected.split())


def run_chain(raw: str, policy: dict) -> dict:
    fields = None
    error = None
    try:
        parsed = parse_json(raw)
        if not isinstance(parsed, dict):
            error = "Извлечение должно быть объектом JSON"
        elif set(parsed) != set(FIELDS):
            fields = parsed
            error = (
                "Нужны ровно три поля layout, size, copies без пропусков и дополнений"
            )
        else:
            fields = parsed
            for field in FIELDS:
                required_type = int if field == "copies" else str
                if (
                    fields[field] is not None
                    and type(fields[field]) is not required_type
                ):
                    error = (
                        f"Поле {field}: ожидается {required_type.__name__} или null, "
                        f"получен {type(fields[field]).__name__}"
                    )
                    break
    except ValueError as exc:
        error = f"Некорректный JSON извлечения: {exc}"
    if error:
        return {
            "raw_extract": raw,
            "fields": fields,
            "technical_error": error,
            "validation": {
                "decision": "technical_error",
                "problems": {},
                "requested_fields": [],
            },
            "reply": None,
        }
    validation = validate_fields(fields, policy)
    reply = render_reply(fields, validation)
    return {
        "raw_extract": raw,
        "fields": fields,
        "technical_error": None,
        "validation": validation,
        "reply": reply,
    }


def check_ids(data: dict, cases: dict, name: str) -> None:
    if set(data) != set(cases):
        raise ValueError(f"{name}: идентификаторы должны точно совпадать с cases.json")


def print_report(report: dict) -> None:
    print(f"Запись: {report['records_source']}")
    for row in report["results"]:
        chain = row["chain"]
        print(f"\n{row['id']}: {row['request']}")
        print(f"  Прямой ответ: {row['direct']['reply']}")
        print(f"  Совпал с эталоном: {row['direct']['matches_expected']}")
        print(f"  Сырое извлечение: {chain['raw_extract']}")
        print(f"  Фактические поля: {json.dumps(chain['fields'], ensure_ascii=False)}")
        if chain["technical_error"]:
            print(f"  Технический сбой: {chain['technical_error']}")
        else:
            print(
                "  Ошибки извлечения:",
                json.dumps(chain["field_errors"], ensure_ascii=False),
            )
            print(f"  Проверка: {chain['validation']['decision']}")
            for field, reason in chain["validation"]["problems"].items():
                print(f"    {LABELS[field]}: {reason}")
            requested = [
                LABELS[field] for field in chain["validation"]["requested_fields"]
            ]
            print(f"  Запрашиваем: {', '.join(requested) or 'ничего'}")
        reply = chain["reply"] if chain["reply"] is not None else "не создан"
        print(f"  Текст цепочки: {reply}")
        print(f"  Совпал с эталоном: {chain['matches_expected']}")
        print(f"  Эталон ответа: {row['expected_reply']}")
    summary = report["summary"]
    print(
        f"\nСовпадений: напрямую {summary['direct_passed']}/{report['total']}, "
        f"цепочкой {summary['chain_passed']}/{report['total']}; "
        f"верных полей {summary['fields_correct']}/{summary['fields_total']}; "
        f"технических сбоев {summary['technical_errors']}"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", metavar="ID", help="показать одну заявку")
    parser.add_argument("--records", type=Path, help="проверить отдельную копию записи")
    parser.add_argument("--json", action="store_true", help="вывести отчёт JSON")
    parser.add_argument(
        "--prompt", choices=("direct", "extract"), help="показать промпт"
    )
    args = parser.parse_args()
    if args.prompt and (not args.case or args.records is not None or args.json):
        parser.error("--prompt требует --case и несовместим с --records/--json")
    root = Path(__file__).resolve().parent
    try:
        cases = read_object(root / "cases.json")
        if not cases or any(
            not key.strip() or not isinstance(value, str) or not value.strip()
            for key, value in cases.items()
        ):
            raise ValueError("cases.json: нужен непустой объект id → текст заявки")
        if args.case is not None and args.case not in cases:
            raise ValueError(f"Неизвестная заявка: {args.case}")
        policy = read_object(root / "policy.json")
        check_policy(policy)
        if args.prompt:
            sys.stdout.write(build_prompt(root, args.prompt, cases[args.case], policy))
            return 0
        expected = read_object(root / "expected.json")
        answers = read_object(root / "answers.json")
        records_path = (
            args.records if args.records is not None else root / "recorded.json"
        )
        records = read_object(records_path)
        for name, data in (
            ("expected.json", expected),
            ("answers.json", answers),
            (records_path.name, records),
        ):
            check_ids(data, cases, name)
        for key in cases:
            fields = expected[key]
            if not isinstance(fields, dict) or set(fields) != set(FIELDS):
                raise ValueError(f"expected.json/{key}: нужны layout, size, copies")
            for field in FIELDS:
                wanted_type = int if field == "copies" else str
                if fields[field] is not None and type(fields[field]) is not wanted_type:
                    raise ValueError(
                        f"expected.json/{key}/{field}: неверный тип эталона"
                    )
            if not isinstance(answers[key], str) or not answers[key].strip():
                raise ValueError(f"answers.json/{key}: нужна непустая строка")
            record = records[key]
            if (
                not isinstance(record, dict)
                or set(record) != {"direct", "extract"}
                or any(not isinstance(value, str) for value in record.values())
            ):
                raise ValueError(
                    f"{records_path.name}/{key}: нужны строки direct и extract"
                )
        selected = {args.case: cases[args.case]} if args.case is not None else cases
        rows = []
        for key, request in selected.items():
            chain = run_chain(records[key]["extract"], policy)
            chain["field_errors"] = None
            if chain["technical_error"] is None:
                chain["field_errors"] = {
                    field: {
                        "expected": expected[key][field],
                        "actual": chain["fields"][field],
                    }
                    for field in FIELDS
                    if type(chain["fields"][field]) is not type(expected[key][field])
                    or chain["fields"][field] != expected[key][field]
                }
            chain["matches_expected"] = matches(chain["reply"], answers[key])
            rows.append(
                {
                    "id": key,
                    "request": request,
                    "expected_fields": expected[key],
                    "expected_reply": answers[key],
                    "direct": {
                        "reply": records[key]["direct"],
                        "matches_expected": matches(
                            records[key]["direct"], answers[key]
                        ),
                    },
                    "chain": chain,
                }
            )
    except (OSError, ValueError) as exc:
        print(f"Ошибка входных данных: {exc}", file=sys.stderr)
        return 2
    report = {
        "mode": "replay",
        "records_source": str(args.records) if args.records else "recorded.json",
        "total": len(rows),
        "summary": {
            "direct_passed": sum(row["direct"]["matches_expected"] for row in rows),
            "chain_passed": sum(row["chain"]["matches_expected"] for row in rows),
            "technical_errors": sum(
                row["chain"]["technical_error"] is not None for row in rows
            ),
            "extraction_mismatches": sum(
                bool(row["chain"]["field_errors"]) for row in rows
            ),
            "fields_correct": sum(
                len(FIELDS) - len(row["chain"]["field_errors"])
                for row in rows
                if row["chain"]["field_errors"] is not None
            ),
            "fields_total": len(FIELDS) * len(rows),
        },
        "results": rows,
    }
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print_report(report)
    return int(
        any(
            not row["direct"]["matches_expected"]
            or not row["chain"]["matches_expected"]
            or bool(row["chain"]["field_errors"])
            for row in rows
        )
    )


if __name__ == "__main__":
    raise SystemExit(main())
