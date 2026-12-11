"""Сравнить сумму по всем строкам с проверкой повторных строк."""

import argparse
import json

from channel_coverage import PERIOD, format_row, get_coverage
from experiment import COUNTS, ROOT, load_json


CASES = ("repeat", "conflict", "clean")
KEY_FIELDS = ("period", "snapshot", "version", "channel")


def rows_for_case(data, case):
    definition = data["definitions"]["return_rate"]
    rows = [
        {
            **row,
            "snapshot": data["snapshot"],
            "version": definition["version"],
            "receipt": f"R{index}",
        }
        for index, row in enumerate(
            (row for row in data["rows"] if row["period"] == PERIOD), start=1
        )
    ]
    if case != "clean":
        marketplace = next(row for row in rows if row["channel"] == "Маркетплейс")
        rows.append({
            **marketplace,
            "receipt": f"R{len(rows) + 1}",
            "returned": marketplace["returned"] + int(case == "conflict"),
        })
    return rows


def check_duplicates(rows):
    by_key = {}
    duplicates = []
    conflicts = []
    for row in rows:
        key = tuple(row[field] for field in KEY_FIELDS)
        if key not in by_key:
            by_key[key] = row
            continue

        first = by_key[key]
        changed_counts = [field for field in COUNTS if row[field] != first[field]]
        finding = {
            "key": dict(zip(KEY_FIELDS, key, strict=True)),
            "first_receipt": first["receipt"],
            "next_receipt": row["receipt"],
            "changed_counts": changed_counts,
        }
        if changed_counts:
            conflicts.append(finding)
        else:
            duplicates.append(finding)
    return list(by_key.values()), duplicates, conflicts


def calculate_result(data, rows):
    coverage = get_coverage({**data, "rows": rows})
    keys = ("status", "overall", "missing_channels", "unexpected_channels",
            "source_reads", "trace")
    return {key: coverage[key] for key in keys}


def compare(data, rows):
    unchecked = calculate_result(data, rows)
    unique_rows, duplicates, conflicts = check_duplicates(rows)
    if conflicts:
        checked = {
            "status": "conflicting_duplicate", "overall": None,
            "source_reads": 0, "trace": [],
        }
    else:
        checked = calculate_result(data, unique_rows)

    definition = data["definitions"]["return_rate"]
    return {
        "period": PERIOD,
        "snapshot": data["snapshot"],
        "version": definition["version"],
        "unit": data["units"][definition["unit_id"]]["symbol"],
        "rows": rows,
        "duplicates": duplicates,
        "conflicts": conflicts,
        "unchecked": unchecked,
        "checked": checked,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASES, default="repeat", help="набор данных")
    parser.add_argument("--json", action="store_true", help="показать результат в JSON")
    args = parser.parse_args()
    data = load_json(ROOT / "data.json")
    result = {"case": args.case, **compare(data, rows_for_case(data, args.case))}
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return

    print(f"{result['case']}, {result['period']}, срез {result['snapshot']}, {result['version']}.")
    for row in result["rows"]:
        print(f"  {row['receipt']}: {row['channel']}, {row['returned']} / {row['delivered']}.")
    categories = (("Повторы", result["duplicates"]), ("Конфликты", result["conflicts"]))
    for heading, findings in categories:
        for finding in findings:
            channel = finding["key"]["channel"]
            fields = ", ".join(finding["changed_counts"])
            difference = f", поля {fields}" if fields else ""
            print(
                f"{heading}: {channel}, {finding['first_receipt']} и "
                f"{finding['next_receipt']}{difference}."
            )
    for name in ("unchecked", "checked"):
        branch = result[name]
        total = branch["overall"]
        summary = format_row(total, result["unit"]) if total is not None else branch["status"]
        print(f"{name}: {summary}")


if __name__ == "__main__":
    main()
