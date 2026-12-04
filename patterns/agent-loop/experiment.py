"""Сравнить фиксированный план и агентный цикл на истории переименования таблиц."""

import argparse
import json
from pathlib import Path

DEFAULT_DATA = Path(__file__).with_name("data.json")
MODES = {"fixed": "Фиксированный план", "loop": "Агентный цикл"}
REASONS = {
    "found": "найдена действующая таблица",
    "plan_end": "закончились шаги фиксированного плана",
    "cycle": "следующее чтение уже выполнено в этом снимке",
    "budget": "исчерпан бюджет чтений",
    "missing": "запрошенной записи нет в снимке",
    "invalid": "запись не прошла проверку",
}


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def valid_record(tool, name, record):
    if not isinstance(record, dict) or not nonempty(record.get("id")):
        return False
    if tool == "history":
        return record.get("from") == name and nonempty(record.get("to"))
    if record.get("type") == "table":
        return nonempty(record.get("table_id"))
    if record.get("type") == "moved":
        return "next" not in record or nonempty(record["next"])
    return False


def next_in_loop(tool, name, record):
    """Выбрать действие по одному уже проверенному нетерминальному ответу."""
    if tool == "history":
        return "catalog", record["to"]
    if "next" in record:
        return "catalog", record["next"]
    return "history", name


def execute(read, start, mode, budget=5, hops=1):
    """read(tool, name) открывает только одну запрошенную запись снимка."""
    if mode not in MODES or not nonempty(start):
        raise ValueError("Нужны известная стратегия и непустое начальное имя")
    if not 1 <= budget <= 9 or not 1 <= hops <= 4:
        raise ValueError("Допустимы бюджет 1–9 чтений и глубина плана 1–4 перехода")

    plan = ["catalog", "history"] * hops + ["catalog"]
    trace = []
    visited = set()
    tool, name = "catalog", start
    target = pending = None

    while True:
        action = (tool, name)
        if action in visited:
            reason = "cycle"
            pending = {"tool": tool, "name": name}
            break
        if len(trace) == budget:
            reason = "budget"
            pending = {"tool": tool, "name": name}
            break
        record = read(tool, name)
        visited.add(action)
        trace.append({"tool": tool, "name": name, "record": record})
        if record is None:
            reason = "missing"
            break
        if not valid_record(tool, name, record):
            reason = "invalid"
            break
        if tool == "catalog" and record["type"] == "table":
            target = {"name": name, "table_id": record["table_id"]}
            reason = "found"
            break
        if mode == "fixed":
            if len(trace) == len(plan):
                reason = "plan_end"
                break
            if tool == "history":
                name = record["to"]
            tool = plan[len(trace)]
        else:
            tool, name = next_in_loop(tool, name, record)

    return {
        "calls": len(trace),
        "reason": reason,
        "target": target,
        "pending": pending,
        "trace": trace,
    }


def compare(data, case_id=None, budget=5, hops=1):
    results = []
    for case in data["cases"]:
        if case_id is not None and case["id"] != case_id:
            continue

        def read(tool, name):
            return case[tool].get(name)

        row = {key: case[key] for key in ("id", "title", "start")}
        for mode in MODES:
            row[mode] = execute(read, case["start"], mode, budget, hops)
        results.append(row)
    if not results:
        raise ValueError(
            f"Сценарий не найден: {case_id}" if case_id else "Нет сценариев"
        )
    return {"budget": budget, "hops": hops, "results": results}


def describe(step):
    record = step["record"]
    if record is None:
        return "нет записи"
    if not valid_record(step["tool"], step["name"], record):
        return json.dumps(record, ensure_ascii=False)
    if step["tool"] == "history":
        return f"{record['id']} · {record['from']} → {record['to']}"
    if record["type"] == "table":
        return f"{record['id']} · действующая таблица {record['table_id']}"
    if "next" in record:
        return f"{record['id']} · новое имя {record['next']}"
    return f"{record['id']} · переименована, требуется история"


def print_comparison(comparison, detailed):
    print(
        f"Бюджет чтений: {comparison['budget']}. Переходов в плане: {comparison['hops']}."
    )
    for row in comparison["results"]:
        print(f"\n{row['id']}. {row['title']} · начало: {row['start']}")
        for mode, title in MODES.items():
            run = row[mode]
            print(f"  {title} — {REASONS[run['reason']]}. Чтений: {run['calls']}.")
            if detailed:
                for i, step in enumerate(run["trace"], start=1):
                    print(f"    {i}. {step['tool']}({step['name']}) → {describe(step)}")
                if run["pending"]:
                    step = run["pending"]
                    print(f"    Не выполнено: {step['tool']}({step['name']})")
            if run["target"]:
                target = run["target"]
                print(f"    Подтверждено: {target['name']} · {target['table_id']}")
            else:
                print("    Действующая таблица не подтверждена.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", metavar="ID", help="показать трассу одного сценария")
    parser.add_argument(
        "--budget",
        type=int,
        choices=range(1, 10),
        default=5,
        help="лимит чтений для каждой стратегии (по умолчанию 5)",
    )
    parser.add_argument(
        "--hops",
        type=int,
        choices=range(1, 5),
        default=1,
        help="сколько переименований допускает фиксированный план (по умолчанию 1)",
    )
    parser.add_argument(
        "--data", type=Path, default=DEFAULT_DATA, help="файл со снимками каталога"
    )
    parser.add_argument(
        "--json", action="store_true", help="вывести результаты и трассы в JSON"
    )
    args = parser.parse_args()
    try:
        data = json.loads(args.data.read_text(encoding="utf-8"))
        result = compare(data, args.case, args.budget, args.hops)
    except (OSError, KeyError, ValueError) as error:
        parser.error(str(error))
    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print_comparison(result, detailed=args.case is not None)


if __name__ == "__main__":
    main()
