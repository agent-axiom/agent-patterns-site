"""Сравнить автоматическую перестановку дат с уточнением интервала."""

import argparse
import json
from datetime import date
from pathlib import Path

from experiment import report_for_interval


START = date(2026, 3, 20)
END = date(2026, 3, 18)
REPLIES = {
    "confirm_swap": (date(2026, 3, 18), date(2026, 3, 20)),
    "correct_start": (date(2026, 3, 12), date(2026, 3, 18)),
    "correct_end": (date(2026, 3, 20), date(2026, 3, 22)),
    "silent": None,
}


def swap_dates(start, end, daily_orders):
    first, last = sorted((start, end))
    return report_for_interval("custom", first, last, daily_orders)


def ask_dates(start, end, reply, daily_orders):
    question = (
        f"Вы указали начало {start:%d.%m.%Y} и конец {end:%d.%m.%Y}. "
        "Какой период взять?"
    )
    if reply is None:
        return question, None
    first, last = reply
    if first > last:
        return question, None
    return question, report_for_interval("custom", first, last, daily_orders)


def date_fields(start, end):
    return {"start": start.isoformat(), "end": end.isoformat()}


def assessment(report, expected):
    if report is None:
        return "pending"
    if expected is None:
        return "unconfirmed"
    matches = all(report[key] == expected[key] for key in ("start", "end"))
    return "match" if matches else "mismatch"


def compare(start, end, reply, daily_orders):
    swapped = swap_dates(start, end, daily_orders)
    question, clarified = ask_dates(start, end, reply, daily_orders)

    # The swap branch acts before any follow-up. The evaluator alone sees
    # the user's intended interval when scoring its report.
    expected = date_fields(*reply) if clarified is not None else None
    return {
        "reply": date_fields(*reply) if reply is not None else None,
        "swap": {
            "question": None,
            "report": swapped,
            "questions": 0,
            "calculations": 1,
            "assessment": assessment(swapped, expected),
        },
        "ask": {
            "question": question,
            "report": clarified,
            "questions": 1,
            "calculations": int(clarified is not None),
            "assessment": assessment(clarified, expected),
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=REPLIES, help="показать один случай")
    parser.add_argument("--json", action="store_true", help="показать результат в JSON")
    args = parser.parse_args()
    data = json.loads(Path(__file__).with_name("data.json").read_text(encoding="utf-8"))
    daily_orders = {
        date.fromisoformat(day): count for day, count in data["daily_orders"].items()
    }
    selected = (args.case,) if args.case is not None else REPLIES
    result = {
        "input": date_fields(START, END),
        "results": {
            case: compare(START, END, REPLIES[case], daily_orders) for case in selected
        },
    }
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return

    print(f"Начало {START:%d.%m.%Y}, конец {END:%d.%m.%Y}.")
    for case, row in result["results"].items():
        print(f"\n{case}")
        for strategy in ("swap", "ask"):
            branch = row[strategy]
            print(
                f"  {strategy}: вопросов {branch['questions']}, "
                f"расчётов {branch['calculations']}, {branch['assessment']}"
            )
            if branch["question"] is not None:
                print(f"    {branch['question']}")
            report = branch["report"]
            if report is None:
                print("    Отчёт ждёт уточнения.")
            else:
                print(
                    f"    Отчёт: {report['start']} — {report['end']}, "
                    f"заказов {report['orders']}."
                )


if __name__ == "__main__":
    main()
