"""Сравнить уточняющий вопрос и явное допущение на одном наборе обращений."""

import argparse
import json
from datetime import date, timedelta
from pathlib import Path


PERIODS = {
    "month": "предыдущий календарный месяц",
    "week": "предыдущая календарная неделя",
}
STRATEGIES = {"ask": "Уточнение", "assume": "Явное допущение"}
METRICS = {
    "questions": "Задано вопросов",
    "redundant_questions": "Вопросов при известном регламенте",
    "first_correct": "Первый отчёт за верный период",
    "wrong_initial": "Первый отчёт за неверный период",
    "revisions": "Выполнено пересчётов",
    "waiting": "Ожидают ответа, отчёта нет",
    "final_correct": "Верный период в итоговом отчёте",
    "final_wrong": "Неверный период в итоговом отчёте",
}
DAY = timedelta(days=1)


def previous_interval(as_of: date, period: str) -> tuple[date, date]:
    """Обе границы включены. as_of — местная календарная дата в Москве."""
    if period == "month":
        last = as_of.replace(day=1) - DAY
        return last.replace(day=1), last
    if period == "week":
        monday = as_of - timedelta(days=as_of.weekday())
        return monday - 7 * DAY, monday - DAY
    raise ValueError(f"Неизвестный период: {period}")


def describe(as_of, period):
    start, end = previous_interval(as_of, period)
    return f"{PERIODS[period]} ({start:%d.%m.%Y} — {end:%d.%m.%Y})"


def make_report(as_of, period, daily_orders):
    start, end = previous_interval(as_of, period)
    return report_for_interval(period, start, end, daily_orders)


def report_for_interval(period, start, end, daily_orders):
    total = sum(count for day, count in daily_orders.items() if start <= day <= end)
    return {
        "period": period,
        "start": start.isoformat(),
        "end": end.isoformat(),
        "orders": total,
    }


def choose_period(cadence, fallback):
    return cadence if cadence is not None else fallback


def run_strategy(strategy, as_of, daily_orders, cadence, fallback, user_reply):
    """Доступ к намерению здесь возможен только через реплику собеседника."""
    trace = []
    reports = []

    def prepare(period):
        report = make_report(as_of, period, daily_orders)
        reports.append(report)
        trace.append(f"Отчёт: {describe(as_of, period)}. Заказов: {report['orders']}.")

    if strategy == "ask":
        trace.append(
            f"Помощник: какой период нужен для отчёта — {describe(as_of, 'month')} "
            f"или {describe(as_of, 'week')}?"
        )
        answer = user_reply(None)
        if answer is None:
            trace.append("Ответа пока нет. Отчёт не сформирован.")
        else:
            trace.append(f"Пользователь: нужен период — {PERIODS[answer]}.")
            prepare(answer)
    else:
        period = choose_period(cadence, fallback)
        basis = "По регламенту" if cadence is not None else "Моё допущение"
        trace.append(f"Помощник: {basis} — {describe(as_of, period)}.")
        prepare(period)
        correction = user_reply(period)
        if correction is not None:
            trace.append(f"Пользователь: поправка — {PERIODS[correction]}.")
            prepare(correction)
    return {"trace": trace, "reports": reports}


def simulate(case, as_of, daily_orders, fallback):
    intent = case["intent"]

    def user_reply(reported_period):
        if case["available"] and reported_period != intent:
            return intent
        return None

    row = dict(case)
    for strategy in STRATEGIES:
        run = run_strategy(
            strategy, as_of, daily_orders, case["cadence"], fallback, user_reply
        )
        reports = run["reports"]
        run["metrics"] = {
            "questions": int(strategy == "ask"),
            "redundant_questions": int(
                strategy == "ask" and case["cadence"] is not None
            ),
            "first_correct": int(bool(reports) and reports[0]["period"] == intent),
            "wrong_initial": int(bool(reports) and reports[0]["period"] != intent),
            "revisions": max(0, len(reports) - 1),
            "waiting": int(not reports),
            "final_correct": int(bool(reports) and reports[-1]["period"] == intent),
            "final_wrong": int(bool(reports) and reports[-1]["period"] != intent),
        }
        row[strategy] = run
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--case", metavar="ID", help="показать один случай, например R3"
    )
    parser.add_argument(
        "--fallback",
        choices=PERIODS,
        default="month",
        help="допущение при отсутствии регламента",
    )
    parser.add_argument(
        "--json", action="store_true", help="напечатать машиночитаемый результат"
    )
    args = parser.parse_args()
    data = json.loads(Path(__file__).with_name("data.json").read_text(encoding="utf-8"))
    as_of = date.fromisoformat(data["as_of"])
    orders = {
        date.fromisoformat(day): count for day, count in data["daily_orders"].items()
    }
    cases = [
        case for case in data["cases"] if args.case is None or case["id"] == args.case
    ]
    if not cases:
        parser.error(f"нет такого случая: {args.case}")
    results = [simulate(case, as_of, orders, args.fallback) for case in cases]
    summary = {
        strategy: {
            key: sum(row[strategy]["metrics"][key] for row in results)
            for key in METRICS
        }
        for strategy in STRATEGIES
    }
    if args.json:
        print(
            json.dumps(
                {
                    "as_of": data["as_of"],
                    "request": data["request"],
                    "fallback": args.fallback,
                    "results": results,
                    "summary": summary,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return
    print(
        f"Запрос: «{data['request']}»\nДата: {as_of:%d.%m.%Y} (Москва). Допущение: {PERIODS[args.fallback]}."
    )
    for row in results:
        print(f"\n{row['id']}. Регламент: {PERIODS.get(row['cadence'], 'не задан')}.")
        for strategy, name in STRATEGIES.items():
            print(f"  {name}")
            for event in row[strategy]["trace"]:
                print(f"    {event}")
        print(
            f"  Сверка: пользователь имел в виду период — {PERIODS[row['intent']]}. "
            f"Пользователь на связи: {'да' if row['available'] else 'нет'}."
        )
    print("\nИтог (уточнение / явное допущение):")
    for key, label in METRICS.items():
        print(f"  {label}: {summary['ask'][key]} / {summary['assume'][key]}")


if __name__ == "__main__":
    main()
