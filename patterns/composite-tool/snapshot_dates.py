"""Сравнить общий итог без сверки с итогом на заданную дату среза."""

import argparse
import json

from channel_coverage import PERIOD, format_row, get_coverage
from experiment import ROOT, load_json


LATE_DATE = "2026-05-22"
CASES = ("mixed-snapshot", "same-snapshot", "wrong-snapshot", "new-snapshot")


def rows_for_case(data, case):
    rows = []
    both_updated = case in ("wrong-snapshot", "new-snapshot")
    for row in data["rows"]:
        if row["period"] != PERIOD:
            continue
        marketplace = row["channel"] == "Маркетплейс"
        updated = both_updated or (marketplace and case == "mixed-snapshot")
        rows.append({
            **row,
            "returned": row["returned"] + int(updated),
            "snapshot": LATE_DATE if updated else data["snapshot"],
            "received_on": LATE_DATE if marketplace or updated else data["snapshot"],
        })
    return rows


def calculate_result(data, rows, snapshot):
    coverage = get_coverage({**data, "rows": rows, "snapshot": snapshot})
    keys = ("status", "snapshot", "overall", "missing_channels", "unexpected_channels",
            "source_reads", "trace")
    return {key: coverage[key] for key in keys}


def compare(data, rows, requested_snapshot):
    snapshots = {row.get("snapshot") for row in rows}
    shared_snapshot = next(iter(snapshots)) if len(snapshots) == 1 else None
    unchecked = calculate_result(data, rows, shared_snapshot)

    mismatched_channels = [
        row["channel"] for row in rows if row.get("snapshot") != requested_snapshot
    ]
    if mismatched_channels:
        checked = {"status": "snapshot_mismatch", "snapshot": None, "overall": None}
    else:
        checked = calculate_result(data, rows, shared_snapshot)

    definition = data["definitions"]["return_rate"]
    return {
        "period": PERIOD,
        "version": definition["version"],
        "unit": data["units"][definition["unit_id"]]["symbol"],
        "requested_snapshot": requested_snapshot,
        "rows": rows,
        "mismatched_channels": mismatched_channels,
        "unchecked": unchecked,
        "checked": checked,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASES, default="mixed-snapshot",
                        help="набор данных")
    parser.add_argument("--json", action="store_true", help="показать результат в JSON")
    args = parser.parse_args()
    data = load_json(ROOT / "data.json")
    requested = LATE_DATE if args.case == "new-snapshot" else data["snapshot"]
    result = {"case": args.case, **compare(data, rows_for_case(data, args.case), requested)}
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return

    print(f"{result['case']}, {result['period']}. Запрошен срез на {requested}.")
    for row in result["rows"]:
        print(f"  {row['channel']}: получено {row['received_on']}, срез {row['snapshot']}.")
    for name in ("unchecked", "checked"):
        branch = result[name]
        total = branch["overall"]
        summary = format_row(total, result["unit"]) if total is not None else branch["status"]
        snapshot = branch["snapshot"] or "—"
        print(f"{name}: {summary}. Общая дата среза: {snapshot}.")
    if result["mismatched_channels"]:
        print("Срез отличается от запрошенного: " + ", ".join(result["mismatched_channels"]))


if __name__ == "__main__":
    main()
