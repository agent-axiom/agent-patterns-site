"""Сравнить явное допущение и выбор стратегии по назначению отчёта."""

import argparse
import json
from datetime import date
from pathlib import Path

from experiment import previous_interval, run_strategy


FALLBACK = "month"
POLICIES = ("assume", "by_destination")
CASES = {
    "D1": {"destination": "preview", "cadence": None, "intent": "week", "available": False},
    "D2": {"destination": "distribution", "cadence": None, "intent": "week", "available": False},
    "D3": {"destination": "distribution", "cadence": None, "intent": "week", "available": True},
    "D4": {"destination": "distribution", "cadence": "month", "intent": "month", "available": False},
}
METRICS = {
    "questions": "Вопросы",
    "calculations": "Расчёты",
    "revisions": "Пересчёты после поправки",
    "ready_to_send": "Готовы к рассылке",
    "draft": "Черновики",
    "waiting_for_period": "Ждут уточнения",
    "wrong_period_ready": "Готовы к рассылке с неверными датами",
}


def strategy_for(policy, destination, cadence):
    if (
        policy == "by_destination"
        and destination == "distribution"
        and cadence is None
    ):
        return "ask"
    return "assume"


def evaluate(policy, case, as_of, daily_orders):
    cadence = case["cadence"]
    destination = case["destination"]
    strategy = strategy_for(policy, destination, cadence)

    # В сценарии доступны только реплики, полученные до установленного срока.
    def user_reply(reported_period):
        if case["available"] and reported_period != case["intent"]:
            return case["intent"]
        return None

    run = run_strategy(strategy, as_of, daily_orders, cadence, FALLBACK, user_reply)
    reports = run["reports"]
    status = "waiting_for_period"
    period_source = None
    if reports:
        status = "draft" if destination == "preview" else "ready_to_send"
        if strategy == "ask" or len(reports) > 1:
            period_source = "reply"
        else:
            period_source = "regulation" if cadence is not None else "assumption"
    wrong_period_ready = False
    if status == "ready_to_send":
        expected_start, expected_end = previous_interval(as_of, case["intent"])
        latest = reports[-1]
        wrong_period_ready = (latest["start"], latest["end"]) != (
            expected_start.isoformat(),
            expected_end.isoformat(),
        )
    return {
        "strategy": strategy,
        "status": status,
        "period_source": period_source,
        **run,
        "metrics": {
            "questions": int(strategy == "ask"),
            "calculations": len(reports),
            "revisions": max(0, len(reports) - 1),
            "ready_to_send": int(status == "ready_to_send"),
            "draft": int(status == "draft"),
            "waiting_for_period": int(status == "waiting_for_period"),
            "wrong_period_ready": int(wrong_period_ready),
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASES, help="показать один случай")
    parser.add_argument("--json", action="store_true", help="показать результат в JSON")
    args = parser.parse_args()
    data = json.loads(Path(__file__).with_name("data.json").read_text(encoding="utf-8"))
    as_of = date.fromisoformat(data["as_of"])
    daily_orders = {
        date.fromisoformat(day): count for day, count in data["daily_orders"].items()
    }
    selected = (args.case,) if args.case is not None else CASES
    results = {}
    for case_id in selected:
        case = CASES[case_id]
        results[case_id] = {
            **case,
            **{policy: evaluate(policy, case, as_of, daily_orders) for policy in POLICIES},
        }
    summary = {
        policy: {
            metric: sum(row[policy]["metrics"][metric] for row in results.values())
            for metric in METRICS
        }
        for policy in POLICIES
    }
    if args.json:
        print(json.dumps({
            "as_of": as_of.isoformat(), "fallback": FALLBACK,
            "results": results, "summary": summary,
        }, ensure_ascii=False, indent=2))
        return

    print(f"Дата запроса: {as_of:%d.%m.%Y}. Состояние к сроку сдачи.")
    for case_id, row in results.items():
        print(f"\n{case_id}. Назначение: {row['destination']}.")
        for policy in POLICIES:
            branch = row[policy]
            print(f"  {policy}: {branch['status']}")
            for event in branch["trace"]:
                print(f"    {event}")
    print("\nИтог (допущение / решение по назначению):")
    for key, label in METRICS.items():
        print(f"  {label}: {summary['assume'][key]} / {summary['by_destination'][key]}")


if __name__ == "__main__":
    main()
