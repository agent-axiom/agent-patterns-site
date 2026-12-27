"""Сравнить ближайший предложенный период с датами из ответа."""

import argparse
import json
from datetime import date
from pathlib import Path

from experiment import PERIODS, previous_interval, report_for_interval


def overlap_days(requested, offered):
    first = max(requested[0], offered[0])
    last = min(requested[1], offered[1])
    return max(0, (last - first).days + 1)


def compare(offered_on, start, end, daily_orders, *, build_report=None):
    if build_report is None:
        build_report = report_for_interval
    requested = start, end
    intervals = {
        period: previous_interval(offered_on, period) for period in PERIODS
    }
    overlaps = {
        period: overlap_days(requested, bounds)
        for period, bounds in intervals.items()
    }
    best = max(overlaps.values())
    candidates = [period for period, days in overlaps.items() if days == best]
    closest = None
    if best == 0:
        closest_status = "no_overlap"
    elif len(candidates) != 1:
        closest_status = "tie"
    else:
        period = candidates[0]
        bounds = intervals[period]
        closest = build_report(period, *bounds, daily_orders)
        closest_status = "selected"

    exact = build_report("custom", start, end, daily_orders)
    expected = start.isoformat(), end.isoformat()
    for report in (closest, exact):
        if report is not None:
            actual = report["start"], report["end"]
            report["matches_requested"] = actual == expected
    return {
        "offered_on": offered_on.isoformat(),
        "requested": {"start": start.isoformat(), "end": end.isoformat()},
        "offered": {
            period: {
                "start": first.isoformat(),
                "end": last.isoformat(),
                "overlap_days": overlaps[period],
            }
            for period, (first, last) in intervals.items()
        },
        "closest_status": closest_status,
        "closest": closest,
        "exact": exact,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", type=date.fromisoformat, metavar="YYYY-MM-DD")
    parser.add_argument("--end", type=date.fromisoformat, metavar="YYYY-MM-DD")
    parser.add_argument("--json", action="store_true", help="показать результат в JSON")
    args = parser.parse_args()
    if (args.start is None) != (args.end is None):
        parser.error("укажите --start и --end вместе")
    start = args.start or date(2026, 3, 12)
    end = args.end or date(2026, 3, 18)
    if start > end:
        parser.error("--start должно быть не позже --end")

    data = json.loads(Path(__file__).with_name("data.json").read_text(encoding="utf-8"))
    daily_orders = {
        date.fromisoformat(day): count for day, count in data["daily_orders"].items()
    }
    result = compare(date.fromisoformat(data["as_of"]), start, end, daily_orders)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return

    print(f"Запрошены даты {start} — {end}.")
    for period, offer in result["offered"].items():
        print(f"  {period}: {offer['start']} — {offer['end']}, общих дней {offer['overlap_days']}.")
    for strategy in ("closest", "exact"):
        report = result[strategy]
        if report is None:
            print(f"{strategy}: отчёт не построен ({result['closest_status']}).")
            continue
        match = "да" if report["matches_requested"] else "нет"
        print(
            f"{strategy}: {report['start']} — {report['end']}, заказов {report['orders']}. "
            f"Даты совпадают с запросом: {match}."
        )


if __name__ == "__main__":
    main()
