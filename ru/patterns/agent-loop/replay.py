"""Проверить два сохранённых диалога Codex по запрошенным ими записям снимка."""

import json
from pathlib import Path

from experiment import DEFAULT_DATA, describe, nonempty, valid_record


def replay(case, run, budget):
    if type(budget) is not int or not 1 <= budget <= 9 or len(run["steps"]) > budget:
        raise ValueError("Число записанных чтений не укладывается в бюджет")
    allowed = {("catalog", case["start"])}
    seen = set()
    trace = []
    target = cycle = None

    for step in run["steps"]:
        action = step["action"]
        tool, name = action["tool"], action["name"]
        request = (tool, name)
        if request in seen:
            raise ValueError(f"Повторное чтение {tool}({name})")
        if request not in allowed:
            raise ValueError(
                f"Для чтения {tool}({name}) нет основания в предыдущем ответе"
            )
        record = case[tool].get(name)
        if not valid_record(tool, name, record) or record != step["observation"]:
            raise ValueError(f"Наблюдение {tool}({name}) не соответствует снимку")
        seen.add(request)
        trace.append({"tool": tool, "name": name, "record": record})
        allowed = set()
        if tool == "catalog" and record["type"] == "table":
            target = {"name": name, "table_id": record["table_id"]}
            continue
        if tool == "catalog":
            allowed.add(("history", name))
            destination = record.get("next")
        else:
            destination = record["to"]
        if destination is not None:
            if ("catalog", destination) in seen:
                cycle = destination
                allowed.clear()
            else:
                allowed.add(("catalog", destination))

    decision = run["decision"]
    if target:
        if decision != {"stop": "found", **target}:
            raise ValueError(
                "Итог не совпал с прочитанной карточкой действующей таблицы"
            )
    elif not (
        cycle
        and set(decision) == {"stop", "reason"}
        and decision["stop"] == "unresolved"
        and nonempty(decision["reason"])
    ):
        raise ValueError("Для записанного завершения нет доказательства в трассе")
    return trace, target, cycle


def main():
    data = json.loads(DEFAULT_DATA.read_text(encoding="utf-8"))
    recording = json.loads(
        Path(__file__).with_name("recorded.json").read_text(encoding="utf-8")
    )
    cases = {case["id"]: case for case in data["cases"]}
    for run in recording["runs"]:
        case = cases[run["case"]]
        trace, target, cycle = replay(case, run, recording["budget"])
        print(f"\n{case['id']}. {case['title']} · чтений {len(trace)}")
        for i, step in enumerate(trace, 1):
            print(f"  {i}. {step['tool']}({step['name']}) → {describe(step)}")
        if target:
            print(f"  Подтверждено: {target['name']} · {target['table_id']}")
        else:
            print(f"  Кольцо замкнулось: catalog({cycle}) уже выполнен.")
            print(f"  Остановка модели: {run['decision']['reason']}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, KeyError, TypeError, ValueError) as error:
        raise SystemExit(f"Не удалось подтвердить запись — {error}") from None
