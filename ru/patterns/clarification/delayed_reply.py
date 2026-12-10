"""Сравнить сохранённые даты с расчётом периода на день ответа."""

import argparse
import json
from datetime import date
from pathlib import Path

from experiment import PERIODS, previous_interval, report_for_interval


def compare(offered_on, reply_on, reply, daily_orders):
    offered = {period: previous_interval(offered_on, period) for period in PERIODS}
    saved_start, saved_end = offered[reply]
    reply_start, reply_end = previous_interval(reply_on, reply)
    saved = report_for_interval(reply, saved_start, saved_end, daily_orders)
    recomputed = report_for_interval(reply, reply_start, reply_end, daily_orders)
    offered_dates = {
        period: {"start": start.isoformat(), "end": end.isoformat()}
        for period, (start, end) in offered.items()
    }
    expected_start = offered_dates[reply]["start"]
    expected_end = offered_dates[reply]["end"]
    for report in (saved, recomputed):
        report["matches_offer"] = (report["start"], report["end"]) == (
            expected_start, expected_end
        )
    return {
        "offered_on": offered_on.isoformat(),
        "reply_on": reply_on.isoformat(),
        "reply": reply,
        "offered": offered_dates,
        "saved": saved,
        "recomputed": recomputed,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reply-on", type=date.fromisoformat, default="2026-03-23",
                        metavar="YYYY-MM-DD", help="дата ответа в часовом поясе Москвы")
    parser.add_argument("--period", choices=PERIODS, default="week", help="выбранный вариант")
    parser.add_argument("--json", action="store_true", help="напечатать машиночитаемый результат")
    args = parser.parse_args()
    data = json.loads(Path(__file__).with_name("data.json").read_text(encoding="utf-8"))
    offered_on = date.fromisoformat(data["as_of"])
    if args.reply_on < offered_on:
        parser.error("дата ответа должна совпадать с датой вопроса или следовать за ней")
    daily_orders = {
        date.fromisoformat(day): count for day, count in data["daily_orders"].items()
    }
    result = compare(offered_on, args.reply_on, args.period, daily_orders)

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return
    print(f"Вопрос задан {result['offered_on']}. Предложены интервалы:")
    for period, interval in result["offered"].items():
        print(f"  {period}: {interval['start']} — {interval['end']}")
    print(f"Ответ от {result['reply_on']}: {result['reply']}.")
    for strategy in ("saved", "recomputed"):
        report = result[strategy]
        match = "да" if report["matches_offer"] else "нет"
        print(
            f"{strategy}: {report['start']} — {report['end']}, заказов {report['orders']}. "
            f"Даты совпадают с предложенными: {match}."
        )


if __name__ == "__main__":
    main()
