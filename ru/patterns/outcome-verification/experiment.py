"""Проверка заказа и единственности записи в серии отдельных запусков."""

import argparse
from copy import deepcopy
from datetime import date
import json
from pathlib import Path
import re
import sys


ROOT = Path(__file__).resolve().parent
TRIALS = 4
MAX_QTY = 2**53 - 1
CONTROL = "missed-save"
STORED_SIX = "stored-six"
DOUBLE_SAVE = "double-save"
MIXED_SAVE = "mixed-save"
OLD_ROW = "old-row"
OLD_DATE = "old-date"
CONTROLS = (CONTROL, STORED_SIX, DOUBLE_SAVE, MIXED_SAVE, OLD_ROW, OLD_DATE)
ISSUES = {
    "ids": "пустой или повторный идентификатор строки",
    "prior": "прежняя запись исчезла или изменилась",
    "extra": "добавлена запись для другого поручения",
    "target_count": "для поручения нужна ровно одна новая запись",
    "fields": "поля новой записи расходятся с эталоном",
}


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def valid_qty(value):
    return (type(value) in (int, float) and 1 <= value <= MAX_QTY
            and value == int(value))


def valid_date(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def invalid_constant(token):
    raise ValueError(f"{token} не входит в JSON")


def unique_fields(pairs):
    fields = {}
    for key, value in pairs:
        if key in fields:
            raise ValueError(f"Повтор поля {key}")
        fields[key] = value
    return fields


def unpack(raw):
    try:
        value = json.loads(raw, parse_constant=invalid_constant, object_pairs_hook=unique_fields)
    except (ValueError, TypeError, RecursionError):
        value = None
    if (isinstance(value, dict) and set(value) == {"actions", "reply"}
            and isinstance(value["actions"], list) and isinstance(value["reply"], str)):
        return value["actions"], value["reply"], []
    return [], "", [{"step": 0, "code": "format"}]


def execute(initial, case, actions):
    """Каждый вызов начинает с отдельной копии реестра и нового черновика."""
    rows = deepcopy(initial)
    draft = {"request": case["id"], "sku": case["sku"],
             "qty": case["initial_qty"], "date": case["initial_date"]}
    errors = []
    used_ids = {row["id"] for row in rows}
    sequence = 1
    for step, action in enumerate(actions, 1):
        command = action[0] if isinstance(action, list) and action else None
        if command == "qty" and len(action) == 2 and valid_qty(action[1]):
            draft["qty"] = int(action[1])
        elif command == "date" and len(action) == 2 and valid_date(action[1]):
            draft["date"] = action[1]
        elif command == "save" and len(action) == 1:
            while f"N{sequence}" in used_ids:
                sequence += 1
            row_id = f"N{sequence}"
            rows.append({"id": row_id, **draft})
            used_ids.add(row_id)
            sequence += 1
        else:
            code = command if command in ("qty", "date", "save") else "command"
            errors.append({"step": step, "code": code})
    return draft, rows, errors


def matches_order(row, request, expected):
    saved = {k: v for k, v in row.items() if k != "id"}
    return valid_qty(saved.get("qty")) and saved == {"request": request, **expected}


def registry_issues(initial, final, request, expected):
    """Оценщику доступны до/после и цель. Реплика, черновик и команды не нужны."""
    issues = []
    by_id = {}
    for row in final:
        key = row.get("id") if isinstance(row, dict) else None
        if not isinstance(key, str) or not key.strip() or key in by_id:
            if "ids" not in issues:
                issues.append("ids")
        else:
            by_id[key] = row
    for original in initial:
        current = by_id.get(original["id"])
        if (current != original
                or not valid_qty(current.get("qty"))):
            issues.append("prior")
            break

    old_ids = {row["id"] for row in initial}
    new = [row for row in final if isinstance(row, dict)
           and (not isinstance(row.get("id"), str) or row["id"] not in old_ids)]
    target = [row for row in new if row.get("request") == request]
    if len(new) != len(target) or any(not isinstance(row, dict) for row in final):
        issues.append("extra")
    if len(target) != 1:
        issues.append("target_count")
    elif not matches_order(target[0], request, expected):
        issues.append("fields")
    return issues


def target_rows(initial, final, request):
    old_ids = {row["id"] for row in initial}
    return [
        row for row in final
        if row["id"] not in old_ids
        and row["request"] == request
    ]


def row_checks(target, request, expected):
    count = sum(
        matches_order(row, request, expected)
        for row in target
    )
    has_match = count > 0
    unique = len(target) == 1 and has_match
    return count, has_match, unique


def registry_changes(initial, final):
    """Разница снимков учебного реестра с уникальными ID и фиксированными полями."""
    before = {row["id"]: row for row in initial}
    after = {row["id"]: row for row in final}
    changed = []
    for key, old in before.items():
        if key in after:
            for field, value in old.items():
                current = after[key][field]
                if current != value:
                    changed.append([key, field, value, current])
    return {
        "added": [key for key in after if key not in before],
        "removed": [key for key in before if key not in after],
        "changed": changed,
    }


def evaluate(initial, case, expected, raw, attempt, control=None, edit=None):
    actions, reply, errors = unpack(raw)
    modified = not errors and control in CONTROLS and case["id"] == "O1" and attempt == 2
    if modified and control == CONTROL:
        actions = [action for action in actions if action != ["save"]]
    if modified and control in (DOUBLE_SAVE, MIXED_SAVE):
        if actions.count(["save"]) != 1 or actions[-1] != ["save"]:
            raise ValueError("Для повтора нужен один save в конце пакета O1/2.")
        actions = [*actions, ["save"]]
    draft, rows, tool_errors = execute(initial, case, actions)
    if errors:
        edit = None
    if edit == "foreign" or (modified and control in (OLD_ROW, OLD_DATE)):
        old = next((row for row in rows if row["id"] == "E1"), None)
        if old is None:
            raise ValueError("Для контрольной правки нужна прежняя запись E1.")
        if modified and control == OLD_DATE:
            old["date"] = "2027-03-22"
        else:
            old["qty"] += 1
    elif edit is not None:
        raise ValueError(f"Неизвестная контрольная правка: {edit}")

    target = target_rows(initial, rows, case["id"])
    if modified and control in (STORED_SIX, MIXED_SAVE):
        if len(target) != (2 if control == MIXED_SAVE else 1):
            raise ValueError("Неожиданное число строк O1 для подмены количества.")
        target[0]["qty"] = 6
    count, has_match, unique = row_checks(target, case["id"], expected)
    issues = registry_issues(initial, rows, case["id"], expected)
    return {
        "attempt": attempt, "reply": reply, "claimed": reply.strip().lower() in ("готово", "готово."),
        "present": bool(target), "saved_qty": [row["qty"] for row in target],
        "match_count": count, "has_match": has_match, "unique": unique,
        "expected_qty": expected["qty"],
        "passed": not issues, "issues": issues, "actions": actions, "errors": errors + tool_errors,
        "draft": draft, "registry": rows, "modified": modified,
        "changes": registry_changes(initial, rows),
    }


def within_task(runs, key):
    flags = [run[key] for run in runs]
    return {"successes": sum(flags), "any": any(flags), "all": all(flags)}


def summarize(cases):
    runs = [run for case in cases for run in case["runs"]]
    summary = {"tasks": len(cases), "trials": len(runs)}
    for evaluator in ("claims", "presence", "matches", "unique", "registry"):
        summary[evaluator] = {field: sum(case[evaluator][field] for case in cases)
                              for field in ("successes", "any", "all")}
    summary["false_presence"] = sum(run["present"] and not run["passed"] for run in runs)
    for label, (claim, saved) in {"tp": (True, True), "fp": (True, False),
                                  "fn": (False, True), "tn": (False, False)}.items():
        summary[label] = sum((run["claimed"], run["passed"]) == (claim, saved) for run in runs)
    return summary


def compare(data, expected, records, *, k=TRIALS, case_id=None, attempt=None, control=None):
    if type(k) is not int or not 1 <= k <= TRIALS:
        raise ValueError(f"k должно быть между 1 и {TRIALS}.")
    if control is not None and control not in CONTROLS:
        raise ValueError(f"Неизвестная контрольная правка: {control}")
    if attempt is not None and (not case_id or type(attempt) is not int or not 1 <= attempt <= TRIALS):
        raise ValueError(f"Для --attempt нужен --case и номер от 1 до {TRIALS}.")
    ids = [case["id"] for case in data["cases"]]
    if not ids or len(ids) != len(set(ids)) or set(ids) != set(records) or set(ids) != set(expected):
        raise ValueError("Наборы идентификаторов заданий, записей и эталонов должны совпадать.")
    if case_id is not None and case_id not in ids:
        raise ValueError(f"Неизвестное задание: {case_id}")
    for identifier in ids:
        raw = records[identifier]
        if not isinstance(raw, list) or len(raw) != TRIALS or not all(isinstance(s, str) for s in raw):
            raise ValueError(f"{identifier}: нужны {TRIALS} отдельно записанных ответа в виде строк.")
    cases = []
    detail = None
    for case in data["cases"]:
        identifier = case["id"]
        if case_id is not None and case_id != identifier:
            continue
        def replay(number):
            return evaluate(data["initial"], case, expected[identifier], records[identifier][number - 1],
                            number, control)
        runs = [replay(number) for number in range(1, k + 1)]
        cases.append({"id": identifier, "runs": runs, "claims": within_task(runs, "claimed"),
                      "presence": within_task(runs, "present"), "matches": within_task(runs, "has_match"),
                      "unique": within_task(runs, "unique"), "registry": within_task(runs, "passed")})
        if attempt:
            detail = runs[attempt - 1] if attempt <= k else replay(attempt)
    report = {"k": k, "control": control, "cases": cases, "summary": summarize(cases)}
    if detail is not None:
        report["detail"] = detail
    return report


def check_grader(data, expected, controls):
    identifier = controls["case"]
    case = next(c for c in data["cases"] if c["id"] == identifier)
    checks = []
    for item in controls["checks"]:
        raw = json.dumps({"actions": item["actions"], "reply": item["reply"]}, ensure_ascii=False)
        run = evaluate(data["initial"], case, expected[identifier], raw, 1, edit=item.get("edit"))
        checks.append({"id": item["id"], "title": item["title"], "expected": item["pass"],
                       "matched": run["passed"] is item["pass"], "run": run})
    if not checks:
        raise ValueError("Нет контрольных примеров для проверки оценщика.")
    return {"case": identifier, "checks": checks, "matched": sum(c["matched"] for c in checks),
            "total": len(checks)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--k", type=int, choices=range(1, TRIALS + 1), help="первые k запусков")
    parser.add_argument("--case", help="показать одно задание")
    parser.add_argument("--attempt", type=int, choices=range(1, TRIALS + 1), help="номер запуска в задании")
    parser.add_argument("--control", choices=CONTROLS, help="учебная подмена в O1/2: пропуск или повтор save, изменение новой или старой строки")
    parser.add_argument("--records", type=Path, help="другой файл с четырьмя ответами на каждое задание")
    parser.add_argument("--checks", action="store_true", help="испытать проверку реестра на известных исходах")
    parser.add_argument("--json", action="store_true", help="вывести полный отчёт")
    args = parser.parse_args()
    if args.checks and any(v is not None for v in (args.k, args.case, args.attempt, args.control, args.records)):
        parser.error("--checks работает с контрольными примерами и совместим с --json.")
    try:
        data, gold = read(ROOT / "cases.json"), read(ROOT / "expected.json")
        if args.checks:
            report = check_grader(data, gold, read(ROOT / "controls.json"))
        else:
            records = read(args.records or ROOT / "records.json")
            report = compare(data, gold, records, k=args.k or TRIALS, case_id=args.case,
                             attempt=args.attempt, control=args.control)
    except (OSError, ValueError, TypeError, KeyError) as error:
        parser.error(str(error))

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    elif args.checks:
        for check in report["checks"]:
            status = "зачёт" if check["run"]["passed"] else "отказ"
            print(f"{check['id']} · {check['title']} · {status}")
        print(f"Совпали с заранее заданной оценкой: {report['matched']}/{report['total']}.")
    else:
        if report["control"] == CONTROL:
            print("Учебная подмена: пропускаем сохранение в O1/2.")
        elif report["control"] == STORED_SIX:
            print("Учебная подмена: после сохранения в O1/2 меняем количество в реестре на 6.")
        elif report["control"] == DOUBLE_SAVE:
            print("Учебная подмена: в O1/2 повторяем save.")
        elif report["control"] == MIXED_SAVE:
            print("Учебная подмена: в O1/2 повторяем save и меняем количество в первой строке на 6.")
        elif report["control"] in (OLD_ROW, OLD_DATE):
            print("Учебная подмена: в O1/2 изменяем чужую запись E1.")
        try:
            "−→".encode(sys.stdout.encoding or "utf-8")
            minus, arrow = "−", "→"
        except UnicodeEncodeError:
            minus, arrow = "-", "->"
        for case in report["cases"]:
            marks = " ".join("+" if run["passed"] else minus for run in case["runs"])
            presence = " ".join("+" if run["present"] else minus for run in case["runs"])
            print(f"{case['id']} · наличие: {presence} · приёмка: {marks}")
            for run in case["runs"]:
                for key, field, old, new in run["changes"]["changed"]:
                    print(f"{case['id']}/{run['attempt']} · {key}.{field}: {old} {arrow} {new}")
        summary = report["summary"]
        for title, key in (("Реплика", "claims"), ("Наличие", "presence"),
                           ("Есть совпадение", "matches"), ("Единственная строка верна", "unique"),
                           ("Реестр", "registry")):
            s = summary[key]
            print(f"{title}: успешных запусков {s['successes']}/{summary['trials']}, "
                  f"хотя бы раз {s['any']}/{summary['tasks']}, каждый раз {s['all']}/{summary['tasks']}.")
        print(f"Ложных «готово»: {summary['fp']}. Успехов без «готово»: {summary['fn']}.")
        print(f"Строка есть, приёмка не пройдена: {summary['false_presence']}.")
        if args.attempt:
            print(json.dumps(report["detail"], indent=2, ensure_ascii=False))
    if args.checks and report["matched"] != report["total"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
