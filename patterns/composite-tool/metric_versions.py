"""Сравнить общий итог без сверки с итогом по заданному определению."""

import argparse
import json

from channel_coverage import PERIOD, format_row, get_coverage
from experiment import ROOT, load_json


CASES = ("mixed-versions", "same-version", "wrong-version", "new-version")
COMPLETED_RETURNS = {"Сайт": 3, "Маркетплейс": 4}


def definitions_by_version(data):
    registered = data["definitions"]["return_rate"]
    completed = {
        **registered,
        "version": "v2",
        "description": (
            "Доля доставленных в выбранном месяце заказов, по которым к дате "
            "среза завершён хотя бы один возврат. Каждый заказ учитывается один раз."
        ),
    }
    return {"v1": registered, "v2": completed}


def rows_for_case(data, case):
    rows = []
    for row in data["rows"]:
        if row["period"] != PERIOD:
            continue
        channel = row["channel"]
        use_v2 = case in ("wrong-version", "new-version") or (
            case == "mixed-versions" and channel == "Маркетплейс"
        )
        rows.append({
            **row,
            "snapshot": data["snapshot"],
            "version": "v2" if use_v2 else "v1",
            "returned": COMPLETED_RETURNS[channel] if use_v2 else row["returned"],
        })
    return rows


def calculate_result(data, rows, definition):
    coverage = get_coverage({
        **data,
        "rows": rows,
        "definitions": {**data["definitions"], "return_rate": definition},
    })
    keys = ("status", "version", "overall", "missing_channels", "unexpected_channels",
            "source_reads", "trace")
    return {key: coverage[key] for key in keys}


def compare(data, rows, requested_version):
    definitions = definitions_by_version(data)
    requested_definition = definitions[requested_version]
    versions = {row.get("version") for row in rows}
    shared_version = next(iter(versions)) if len(versions) == 1 else None
    unchecked_definition = definitions.get(shared_version, {
        **requested_definition,
        "version": None,
        "description": "Сумма полученных счётчиков без единой версии определения.",
    })
    unchecked = calculate_result(data, rows, unchecked_definition)

    mismatched_channels = [
        row["channel"] for row in rows if row.get("version") != requested_version
    ]
    if mismatched_channels:
        checked = {"status": "definition_mismatch", "version": None, "overall": None}
    else:
        checked = calculate_result(data, rows, requested_definition)

    return {
        "period": PERIOD,
        "snapshot": data["snapshot"],
        "unit": data["units"][requested_definition["unit_id"]]["symbol"],
        "requested_version": requested_version,
        "rows": rows,
        "mismatched_channels": mismatched_channels,
        "unchecked": unchecked,
        "checked": checked,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASES, default="mixed-versions",
                        help="набор данных")
    parser.add_argument("--json", action="store_true", help="показать результат в JSON")
    args = parser.parse_args()
    data = load_json(ROOT / "data.json")
    requested_version = "v2" if args.case == "new-version" else "v1"
    result = {
        "case": args.case,
        **compare(data, rows_for_case(data, args.case), requested_version),
    }
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return

    print(f"{result['case']}, {result['period']}. Срез {result['snapshot']}.")
    print(f"Запрошено определение {requested_version}.")
    for row in result["rows"]:
        print(f"  {row['channel']}: {row['returned']} / {row['delivered']}, {row['version']}.")
    for name in ("unchecked", "checked"):
        branch = result[name]
        total = branch["overall"]
        summary = format_row(total, result["unit"]) if total is not None else branch["status"]
        version = branch["version"] or "—"
        print(f"{name}: {summary}. Общая версия определения: {version}.")
    if result["mismatched_channels"]:
        print("Версия отличается от запрошенной: " + ", ".join(result["mismatched_channels"]))


if __name__ == "__main__":
    main()
