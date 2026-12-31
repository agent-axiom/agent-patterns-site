"""Сравнить уточнение начальной даты с черновым расчётом по допущению."""

import argparse
import json
from datetime import date
from pathlib import Path

from experiment import previous_interval, report_for_interval


CASES = ("corrects", "confirms", "silent")


def clarify_dates(start, end, *, previous_questions, draft=None):
    return {
        "status": "waiting_for_dates",
        "question": (
            f"Начало {start:%d.%m.%Y} позже конца {end:%d.%m.%Y}. "
            "С какого по какое число считать?"
        ),
        "questions": previous_questions + 1,
        "calculations": int(draft is not None),
        "draft": draft,
        "final": None,
    }


def ask_start(end, follow_up, daily_orders):
    if follow_up is not None and follow_up > end:
        return clarify_dates(follow_up, end, previous_questions=1)
    final = None
    if follow_up is not None:
        final = report_for_interval("custom", follow_up, end, daily_orders)
    return {
        "status": "final" if final is not None else "waiting_for_start",
        "question": f"С какого числа считать? {end:%d.%m.%Y} включу.",
        "questions": 1,
        "calculations": int(final is not None),
        "draft": None,
        "final": final,
    }


def assume_start(start, end, follow_up, daily_orders):
    if start > end:
        return ask_start(end, follow_up, daily_orders)
    draft = report_for_interval("custom", start, end, daily_orders)
    if follow_up is not None and follow_up > end:
        return clarify_dates(follow_up, end, previous_questions=0, draft=draft)
    final = None
    calculations = 1
    if follow_up == start:
        final = draft
    elif follow_up is not None:
        final = report_for_interval("custom", follow_up, end, daily_orders)
        calculations += 1
    return {
        "status": "final" if final is not None else "draft_only",
        "assumption": f"Черновик. Беру {start:%d.%m.%Y} из предложенной недели.",
        "question": None,
        "questions": 0,
        "calculations": calculations,
        "draft": draft,
        "final": final,
    }


def run_cases(offered_on, daily_orders, selected_cases):
    assumed_start, _ = previous_interval(offered_on, "week")
    end = date(2026, 3, 18)
    follow_ups = {
        "corrects": date(2026, 3, 12),
        "confirms": assumed_start,
        "silent": None,
    }
    # The prepared reply supplies only the end. Any later answer supplies the start.
    results = {}
    for case in selected_cases:
        follow_up = follow_ups[case]
        results[case] = {
            "follow_up": follow_up.isoformat() if follow_up is not None else None,
            "ask": ask_start(end, follow_up, daily_orders),
            "assume": assume_start(assumed_start, end, follow_up, daily_orders),
        }
    return {
        "offered_on": offered_on.isoformat(),
        "reply_on": "2026-03-23",
        "known": {"start": None, "end": end.isoformat()},
        "assumed_start": assumed_start.isoformat(),
        "results": results,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASES, help="показать один случай")
    parser.add_argument("--json", action="store_true", help="показать результат в JSON")
    args = parser.parse_args()
    data = json.loads(Path(__file__).with_name("data.json").read_text(encoding="utf-8"))
    daily_orders = {
        date.fromisoformat(day): count for day, count in data["daily_orders"].items()
    }
    selected_cases = (args.case,) if args.case is not None else CASES
    result = run_cases(date.fromisoformat(data["as_of"]), daily_orders, selected_cases)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return

    print(f"Ответ от {result['reply_on']}: по {result['known']['end']} включительно.")
    for case, row in result["results"].items():
        print(f"\n{case}: начальная дата в следующей реплике — {row['follow_up'] or 'ответа нет'}")
        for strategy in ("ask", "assume"):
            branch = row[strategy]
            print(
                f"  {strategy}: {branch['status']}, "
                f"вопросов {branch['questions']}, расчётов {branch['calculations']}"
            )
            print(f"    {branch['question'] or branch['assumption']}")
            for label, key in (("черновик", "draft"), ("итог", "final")):
                report = branch[key]
                if report is not None:
                    print(
                        f"    {label}: {report['start']} — {report['end']}, "
                        f"заказов {report['orders']}"
                    )


if __name__ == "__main__":
    main()
