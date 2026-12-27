"""Проверить строки по запросу и решить, можно ли вернуть общий процент."""

import argparse
import json

from channel_coverage import EXPECTED_CHANNELS, PERIOD, format_row, get_coverage
from duplicate_channels import check_duplicates, rows_for_case
from experiment import ROOT, InvalidCounts, check_counts, load_json


CASES = ("F1", "F2", "F3", "F4")
SCOPE_FIELDS = ("period", "snapshot", "version")
COVERAGE_FIELDS = (
    "expected_channels", "observed_channels", "missing_channels", "unexpected_channels"
)


def batch_for_case(data, case):
    if case == "F3":
        return rows_for_case(data, "conflict")
    if case == "F1":
        rows = rows_for_case(data, "repeat")
        marketplace = rows[1]
        return [*rows, {**marketplace, "receipt": "R4", "version": "v2", "returned": 4}]

    site, marketplace = rows_for_case(data, "clean")
    if case == "F2":
        return [
            site,
            {**marketplace, "receipt": "R2", "snapshot": "2026-05-22", "returned": 7},
            {**marketplace, "receipt": "R3", "version": "v2", "returned": 4},
        ]
    return [{**row, "delivered": 0, "returned": 0} for row in (site, marketplace)]


def request_for(data):
    return {
        "period": PERIOD,
        "snapshot": data["snapshot"],
        "version": data["definitions"]["return_rate"]["version"],
        "expected_channels": list(EXPECTED_CHANNELS),
    }


def validate_breakdown(data, rows):
    request = request_for(data)
    matching = []
    rejected = []
    for row in rows:
        fields = [field for field in SCOPE_FIELDS if row.get(field) != request[field]]
        if fields:
            rejected.append({"receipt": row["receipt"], "fields": fields})
        else:
            matching.append(row)

    # A malformed repeat can compare equal to a valid row (e.g. True == 1).
    for row in matching:
        try:
            check_counts(row, row["receipt"])
        except InvalidCounts as error:
            return {
                "rows": rows,
                "rejected": rejected,
                "duplicates": [],
                "conflicts": [],
                "status": "invalid_counts",
                "error": error.detail,
                "coverage": None,
                "overall": None,
                "source_reads": 0,
                "trace": [],
            }

    unique, duplicates, conflicts = check_duplicates(matching)
    result = {
        "rows": rows,
        "rejected": rejected,
        "duplicates": duplicates,
        "conflicts": conflicts,
    }
    if conflicts:
        return {
            **result,
            "status": "conflicting_duplicate",
            "coverage": None,
            "overall": None,
            "source_reads": 0,
            "trace": [],
        }

    coverage = get_coverage({**data, "rows": unique}, request["period"])
    return {
        **result,
        "status": coverage["status"],
        "coverage": {field: coverage[field] for field in COVERAGE_FIELDS},
        "overall": coverage["overall"],
        "source_reads": coverage["source_reads"],
        "trace": coverage["trace"],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASES, help="показать один случай")
    parser.add_argument("--json", action="store_true", help="показать результат в JSON")
    args = parser.parse_args()
    data = load_json(ROOT / "data.json")
    request = request_for(data)
    selected = (args.case,) if args.case is not None else CASES
    results = {
        case: validate_breakdown(data, batch_for_case(data, case))
        for case in selected
    }
    if args.json:
        print(json.dumps({"request": request, "results": results}, ensure_ascii=False, indent=2))
        return

    definition = data["definitions"]["return_rate"]
    unit = data["units"][definition["unit_id"]]["symbol"]
    print(f"{request['period']}, срез {request['snapshot']}, {request['version']}.")
    for case, result in results.items():
        total = result["overall"]
        summary = format_row(total, unit) if total is not None else result["status"]
        print(f"{case}: {summary}")
        if result["status"] == "invalid_counts":
            error = result["error"]
            print(f"  {error['receipt']}: {error['field']} — {error['reason']}.")
        for row in result["rejected"]:
            print(f"  За пределами запроса: {row['receipt']}, {', '.join(row['fields'])}.")
        for finding in result["duplicates"]:
            print(f"  Повтор: {finding['next_receipt']} совпадает с {finding['first_receipt']}.")
        for finding in result["conflicts"]:
            fields = ", ".join(finding["changed_counts"])
            print(
                f"  Конфликт: {finding['first_receipt']} и {finding['next_receipt']}, "
                f"поля {fields}."
            )
        coverage = result["coverage"]
        if coverage is not None and coverage["missing_channels"]:
            print("  Пропущены каналы: " + ", ".join(coverage["missing_channels"]) + ".")


if __name__ == "__main__":
    main()
