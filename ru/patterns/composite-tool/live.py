"""Получить новую последовательность действий от модели в локальном Ollama."""

import argparse
import http.client
import json
from pathlib import Path
import sys

from experiment import ROOT, Tools, load_json, replay_agent


INSTRUCTION = """Ты вычисляешь показатель с помощью инструментов. На каждом ходу
верни один JSON-объект {"name": имя, "args": объект аргументов}.
Доступны get_definition(metric), get_counts(period, group_by) и get_unit(unit_id).
Идентификатор доли возвратов — return_rate. Период задай как ГГГГ-ММ,
группировку как total или channel. Для каждого запроса получи определение,
числа и правила единицы измерения, даже если за месяц нет записей. Результат
каждого действия придёт в следующем сообщении. Когда сведения собраны, верни
finish с именами полей numerator и denominator, значения которых берутся из
описания показателя. Программа выполнит арифметику. Только одно действие за ход."""


def next_action(model, messages):
    payload = {"model": model, "messages": messages, "stream": False, "format": "json"}
    connection = http.client.HTTPConnection("127.0.0.1", 11434, timeout=180)
    try:
        connection.request(
            "POST",
            "/api/chat",
            json.dumps(payload).encode("utf-8"),
            {"Content-Type": "application/json"},
        )
        response = connection.getresponse()
        body = response.read()
        if response.status != 200:
            raise ValueError(
                f"Ollama вернул HTTP {response.status}\n{body[:300].decode('utf-8', 'replace')}"
            )
    finally:
        connection.close()
    envelope = json.loads(body)
    if not isinstance(envelope, dict) or envelope.get("done") is not True:
        raise ValueError("Генерация Ollama не завершилась")
    action = json.loads(envelope["message"]["content"])
    if not isinstance(action, dict) or set(action) != {"name", "args"}:
        raise ValueError("Ожидался один JSON-объект с полями name и args")
    if not isinstance(action["name"], str) or not isinstance(action["args"], dict):
        raise ValueError("Имя инструмента должно быть строкой, аргументы — объектом")
    return action


def collect_run(question, tools, choose):
    """Собрать действия и отдельно вернуть результат проверки записи."""
    messages = [
        {"role": "system", "content": INSTRUCTION},
        {"role": "user", "content": question},
    ]
    actions = []
    for _ in range(8):
        action = choose(messages)
        name, args = action["name"], action["args"]
        actions.append(action)
        if name == "finish":
            # Only the checker repeats the reads, using the same in-memory snapshot.
            return actions, replay_agent(tools.data, actions)
        observation = tools.call(name, args)
        messages.extend(
            [
                {
                    "role": "assistant",
                    "content": json.dumps(action, ensure_ascii=False),
                },
                {
                    "role": "user",
                    "content": json.dumps(
                        {"tool": name, "result": observation}, ensure_ascii=False
                    ),
                },
            ]
        )
    raise ValueError("Модель не завершила расчёт за восемь ходов")


def collect(model, question, tools):
    start = len(tools.trace)
    actions, check = collect_run(question, tools, lambda messages: next_action(model, messages))
    print(
        f"Чтения агента: {len(tools.trace) - start}. "
        f"Чтения при проверке записи: {check['source_reads']}.",
        file=sys.stderr,
    )
    return actions


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", help="имя уже установленной модели Ollama")
    parser.add_argument(
        "--output", type=Path, required=True, help="новый файл для действий модели"
    )
    args = parser.parse_args()
    try:
        if args.output.exists():
            raise ValueError(f"Файл {args.output} уже существует. Выберите новое имя.")
        data = load_json(ROOT / "data.json")
        decisions = {}
        for case in data["cases"]:
            print(f"{case['id']}: {case['question']}", file=sys.stderr, flush=True)
            decisions[case["id"]] = collect(args.model, case["question"], Tools(data))
        serialized = json.dumps(decisions, ensure_ascii=False, indent=2) + "\n"
        with args.output.open("x", encoding="utf-8") as output:
            output.write(serialized)
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        http.client.HTTPException,
    ) as error:
        parser.exit(2, f"Не удалось записать действия: {error}\n")
    print(f"Запись сохранена в {args.output}")


if __name__ == "__main__":
    main()
