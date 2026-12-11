"""Сравнить ноль доставок с пропущенной строкой по каналу."""

import argparse
import json

from channel_shares import get_return_breakdown
from experiment import ROOT, load_json


PERIOD = "2026-02"
# Список каналов задан условиями отчёта.
EXPECTED_CHANNELS = ("Сайт", "Маркетплейс")
CASES = ("zero-deliveries", "missing-channel", "complete", "zero-returns")


def data_for_case(data, case):
    if case == "complete":
        return data

    rows = []
    for row in data["rows"]:
        if row["period"] == PERIOD and row["channel"] == "Маркетплейс":
            if case == "missing-channel":
                continue
            row = {**row, "returned": 0}
            if case == "zero-deliveries":
                row["delivered"] = 0
        rows.append(row)
    return {**data, "rows": rows}


def get_coverage(data, period=PERIOD):
    breakdown = get_return_breakdown(data, period)
    by_channel = {row["channel"]: row for row in breakdown["channels"]}
    missing_channels = [name for name in EXPECTED_CHANNELS if name not in by_channel]
    unexpected_channels = sorted(by_channel.keys() - set(EXPECTED_CHANNELS))

    pooled = breakdown["pooled"]
    observed = None if pooled is None else {**pooled, "channel": "По полученным каналам"}
    status = breakdown["status"]
    if missing_channels:
        status = "incomplete_coverage"
    elif unexpected_channels:
        status = "scope_mismatch"
    overall = pooled if status == "ok" else None

    channels = breakdown["channels"] + [
        {
            "channel": name,
            "status": "missing_data",
            "numerator": None,
            "denominator": None,
            "value": None,
        }
        for name in missing_channels
    ]
    metadata = ("period", "snapshot", "version", "numerator_key", "denominator_key",
                "unit", "source_reads", "trace")
    return {
        **{key: breakdown[key] for key in metadata},
        "status": status,
        "expected_channels": list(EXPECTED_CHANNELS),
        "observed_channels": list(by_channel),
        "missing_channels": missing_channels,
        "unexpected_channels": unexpected_channels,
        "channels": channels,
        "observed": observed,
        "overall": overall,
    }


def format_row(row, unit):
    if row["status"] == "missing_data":
        return row["status"]
    value = row["status"] if row["value"] is None else f"{row['value']:g}{unit}"
    return f"{row['numerator']} / {row['denominator']} → {value}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASES, default="zero-deliveries",
                        help="набор данных")
    parser.add_argument("--json", action="store_true", help="показать результат в JSON")
    args = parser.parse_args()
    data = load_json(ROOT / "data.json")
    report = {"case": args.case, **get_coverage(data_for_case(data, args.case))}
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return

    unit = report["unit"]
    print(f"{args.case}, {report['period']}")
    for row in report["channels"]:
        print(f"  {row['channel']}: {format_row(row, unit)}")
    if report["observed"] is not None:
        print(f"По полученным каналам: {format_row(report['observed'], unit)}")
    total = report["overall"]
    print(f"Все ожидаемые каналы: {format_row(total, unit) if total else report['status']}")


if __name__ == "__main__":
    main()
