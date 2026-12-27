"""Check the dates returned by a report builder, including two simulated faults."""

import argparse
import json
from datetime import date, timedelta
from pathlib import Path

from experiment import report_for_interval
from explicit_dates import compare


# Each fault changes the calculation, leaving the user's dates intact.
def late_start(period, start, end, daily_orders):
    return report_for_interval(period, start + timedelta(days=1), end, daily_orders)


def early_end(period, start, end, daily_orders):
    return report_for_interval(period, start, end - timedelta(days=1), daily_orders)


CASES = {
    "original":   ("2026-03-09", "2026-03-15", report_for_interval),
    "late-start": ("2026-03-09", "2026-03-15", late_start),
    "early-end":  ("2026-03-09", "2026-03-15", early_end),
    "custom":     ("2026-03-12", "2026-03-18", report_for_interval),
    "same-total": ("2026-03-12", "2026-03-18", late_start),
    "tie":        ("2026-02-28", "2026-03-09", report_for_interval),
    "no-overlap": ("2026-03-16", "2026-03-18", report_for_interval),
}


def run(case):
    data = json.loads(Path(__file__).with_name("data.json").read_text(encoding="utf-8"))
    counts = {date.fromisoformat(d): n for d, n in data["daily_orders"].items()}
    start, end, builder = CASES[case]
    return compare(
        date.fromisoformat(data["as_of"]), date.fromisoformat(start),
        date.fromisoformat(end), counts, build_report=builder,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASES, help="Run one case")
    parser.add_argument("--json", action="store_true", help="Print the complete reports")
    args = parser.parse_args()
    results = {case: run(case) for case in ([args.case] if args.case else CASES)}
    if args.json:
        print(json.dumps(results, ensure_ascii=False, indent=2))
        return
    for case, result in results.items():
        request = result["requested"]
        print(f"{case} · requested {request['start']} … {request['end']}")
        for branch in ("closest", "exact"):
            report = result[branch]
            if report is None:
                print(f"  {branch}: {result['closest_status']}")
                continue
            print(f"  {branch}: {report['start']} … {report['end']}, "
                  f"orders={report['orders']}, matches_requested={report['matches_requested']}")


if __name__ == "__main__":
    main()
