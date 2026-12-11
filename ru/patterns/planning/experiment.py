"""Сравнить фиксированный план и его пересмотр при подготовке отчёта."""

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CHANNELS = ("shop", "market")
CHANNEL_FOR = {"shop": "shop", "market": "market", "archive": "market"}
INITIAL_PLAN = ("shop", "market", "market", "archive")
SOURCE_NAMES = {"shop": "сайт", "market": "маркетплейс", "archive": "архив"}
STRATEGY_NAMES = {"fixed": "Фиксированный план", "revised": "С пересмотром"}
READ_OUTCOMES = ("timeout", "maintenance", "unavailable")
REASONS = {
    "accepted": "данные приняты",
    "timeout": "истекло время ожидания",
    "maintenance": "источник сообщил о техработах",
    "unavailable": "источник недоступен",
    "wrong_channel": "данные другого канала",
    "wrong_period": "данные за другой месяц",
    "not_closed": "месяц не закрыт",
    "invalid_count": "нужно целое неотрицательное число доставок",
    "invalid_payload": "повреждён ответ источника",
}
STOP_REASONS = {
    "complete": "подтверждены оба канала",
    "budget": "исчерпан бюджет чтений",
    "plan_exhausted": "исчерпаны разрешённые шаги",
    "partial_by_choice": "решили вернуть частичный отчёт без повтора",
}


class Sources:
    """Каждый вызов читает очередной ответ одного источника из учебной записи."""

    def __init__(self, case, payloads):
        self.scripts = {source: iter(case.get(source, [])) for source in CHANNEL_FOR}
        self.payloads = payloads

    def read(self, source):
        token = next(self.scripts[source], "unavailable")
        if not isinstance(token, str):
            return None
        if token in READ_OUTCOMES:
            return {"error": token}
        return self.payloads.get(token)


def check_response(response, source, period):
    if not isinstance(response, dict):
        return "invalid", "invalid_payload"
    if "error" in response:
        code = response["error"]
        if code in READ_OUTCOMES:
            return code, code
        return "invalid", "invalid_payload"
    if response.get("channel") != CHANNEL_FOR[source]:
        return "invalid", "wrong_channel"
    if response.get("period") != period:
        return "invalid", "wrong_period"
    if response.get("closed") is not True:
        return "invalid", "not_closed"
    count = response.get("delivered")
    if type(count) is not int or count < 0:
        return "invalid", "invalid_count"
    return "accepted", "accepted"


def revise(source, observation, queue):
    """Перенести архив вперёд при техработах или непригодном ответе площадки."""
    if (
        source == "market"
        and observation not in ("accepted", "timeout")
        and queue == ["market", "archive"]
    ):
        revision = {"action": "archive", "reason": "switch_to_archive", "before": queue}
        return ["archive", "market"], revision
    return queue, None


def assemble(accepted):
    missing = [channel for channel in CHANNELS if channel not in accepted]
    subtotal = sum(row["delivered"] for row in accepted.values()) if accepted else None
    if not missing:
        status = "full"
    elif accepted:
        status = "partial"
    else:
        status = "unavailable"
    return {
        "status": status,
        "accepted": accepted,
        "missing": missing,
        "subtotal": subtotal,
        "total": None if missing else subtotal,
    }


def run(strategy, period, budget, read, *, stop_on_stale=False):
    if budget not in (2, 3, 4):
        raise ValueError("Лимит чтений должен быть равен 2, 3 или 4")
    if strategy not in STRATEGY_NAMES:
        raise ValueError(f"Неизвестная стратегия: {strategy}")
    initial_plan = list(INITIAL_PLAN)
    queue = initial_plan.copy()
    accepted = {}
    trace = []
    while queue and len(trace) < budget:
        source = queue.pop(0)
        response = read(source)
        observation, reason = check_response(response, source, period)
        if observation == "accepted":
            channel = CHANNEL_FOR[source]
            accepted[channel] = {"source": source, "delivered": response["delivered"]}
            # Повтор или резервная копия этого же канала больше не нужны.
            queue = [step for step in queue if CHANNEL_FOR[step] != channel]
        revision = None
        if strategy == "revised":
            queue, revision = revise(source, observation, queue)
        trace.append(
            {
                "source": source,
                "response": response,
                "observation": observation,
                "reason": reason,
                "revision": revision,
                "queue": queue.copy(),
                "remaining": budget - len(trace) - 1,
            }
        )
        if (
            stop_on_stale
            and source == "archive"
            and reason == "wrong_period"
            and "shop" in accepted
            and queue == ["market"]
            and len(trace) < budget
        ):
            break
    report = assemble(accepted)
    if report["status"] == "full":
        stop = "complete"
    elif not queue:
        stop = "plan_exhausted"
    elif len(trace) < budget:
        stop = "partial_by_choice"
    else:
        stop = "budget"
    return {
        "initial_plan": initial_plan,
        "trace": trace,
        "calls": len(trace),
        "stop": stop,
        "report": report,
    }


def compare(data, cases, budget):
    results = []
    for case in cases:
        row = {"id": case["id"], "title": case["title"]}
        for strategy in STRATEGY_NAMES:
            # Обе стратегии начинают с первого ответа каждого источника.
            sources = Sources(case, data["payloads"])
            row[strategy] = run(strategy, data["period"], budget, sources.read)
        results.append(row)
    return {"period": data["period"], "budget": budget, "results": results}


def plan_text(sources):
    return " → ".join(SOURCE_NAMES[source] for source in sources) or "пусто"


def result_text(report):
    if report["status"] == "full":
        return f"Полный отчёт, всего {report['total']}"
    if report["status"] == "unavailable":
        return "Нет подтверждённых каналов, отчёт недоступен"
    missing = ", ".join(SOURCE_NAMES[channel] for channel in report["missing"])
    return (
        f"Частичный отчёт, по подтверждённым каналам {report['subtotal']}. "
        f"Нет данных: {missing}. Общий итог неизвестен"
    )


def print_result(row, detailed):
    print(f"\n{row['id']}  {row['title']}")
    for strategy, title in STRATEGY_NAMES.items():
        path = row[strategy]
        print(f"  {title}. {result_text(path['report'])}. Чтений: {path['calls']}.")
        if not detailed:
            continue
        print(f"    Начальный план: {plan_text(path['initial_plan'])}")
        for index, event in enumerate(path["trace"], start=1):
            source = SOURCE_NAMES[event["source"]]
            response = json.dumps(event["response"], ensure_ascii=False)
            print(f"    {index}. {source}: {response} — {REASONS[event['reason']]}")
            revision = event["revision"]
            if revision:
                print(
                    f"       Было запланировано: {plan_text(revision['before'])}. "
                    "Архив перенесён перед повтором."
                )
            print(
                f"       Осталось чтений: {event['remaining']}. "
                f"Очередь: {plan_text(event['queue'])}."
            )
        print(f"    Остановка: {STOP_REASONS[path['stop']]}.")
        if path["stop"] == "budget":
            print("    Шаги, оставшиеся в очереди, не выполнялись.")
        for channel, item in path["report"]["accepted"].items():
            print(
                f"    {SOURCE_NAMES[channel]}: {item['delivered']} "
                f"(источник: {SOURCE_NAMES[item['source']]})"
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", metavar="ID", help="показать ход одного сценария, например P3")
    parser.add_argument(
        "--budget",
        type=int,
        choices=(2, 3, 4),
        default=3,
        help="общий лимит чтений для каждой стратегии",
    )
    parser.add_argument("--json", action="store_true", help="вывести отчёт и журнал шагов в JSON")
    parser.add_argument(
        "--scenarios",
        type=Path,
        default=ROOT / "scenarios.json",
        metavar="FILE",
        help="прочитать сценарии из этого файла (по умолчанию соседний scenarios.json)",
    )
    args = parser.parse_args()
    try:
        data = json.loads(args.scenarios.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        parser.error(f"Не удалось прочитать сценарии: {error}")
    cases = [case for case in data["cases"] if args.case is None or case["id"] == args.case]
    if not cases:
        parser.error(f"Неизвестный сценарий: {args.case}")
    result = compare(data, cases, args.budget)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"{data['request']}\nПериод: {result['period']}. Бюджет на стратегию: {args.budget}.")
        for row in result["results"]:
            print_result(row, args.case is not None)


if __name__ == "__main__":
    main()
