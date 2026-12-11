"""Сравнить среднее долей по каналам с долей по всем заказам."""

import argparse
import json
from decimal import Decimal, ROUND_HALF_UP
from fractions import Fraction

from experiment import COUNTS, ROOT, Tools, calculate, load_json


PERIODS = {
    "february": "2026-02",
    "equal-volume": "2026-02",
    "march": "2026-03",
    "april": "2026-04",
}


def get_return_breakdown(data, period):
    tools = Tools(data)
    definition = tools.call("get_definition", {"metric": "return_rate"})
    counts = tools.call("get_counts", {"period": period, "group_by": "channel"})
    unit = tools.call("get_unit", {"unit_id": definition["unit_id"]})
    numerator = definition["numerator"]
    denominator = definition["denominator"]
    options = {
        "unit": unit,
        "period": period,
        "snapshot": data["snapshot"],
        "version": definition["version"],
        "numerator": numerator,
        "denominator": denominator,
    }
    channels = calculate(counts, group_by="channel", **options)
    pooled_counts = []
    if counts:
        pooled_counts.append({
            "channel": "Все каналы",
            numerator: sum(row[numerator] for row in counts),
            denominator: sum(row[denominator] for row in counts),
        })
    total = calculate(pooled_counts, group_by="total", **options)
    return {
        "status": total["status"],
        "period": total["period"],
        "snapshot": total["snapshot"],
        "version": total["version"],
        "numerator_key": total["numerator_key"],
        "denominator_key": total["denominator_key"],
        "unit": total["unit"],
        "multiplier": unit["multiplier"],
        "decimals": unit["decimals"],
        "channels": channels["values"],
        "pooled": total["values"][0] if total["values"] else None,
        "source_reads": len(tools.trace),
        "trace": tools.trace,
    }


def mean_channel_shares(breakdown):
    channels = breakdown["channels"]
    if not channels:
        return {"status": "no_data", "value": None}
    if any(row["denominator"] == 0 for row in channels):
        return {"status": "zero_denominator", "value": None}

    share = sum(Fraction(row["numerator"], row["denominator"]) for row in channels)
    mean = share / len(channels)
    scaled = Decimal(mean.numerator) * breakdown["multiplier"] / mean.denominator
    quantum = Decimal(1).scaleb(-breakdown["decimals"])
    return {"status": "ok", "value": float(scaled.quantize(quantum, rounding=ROUND_HALF_UP))}


def with_equal_february_volumes(data):
    rows = []
    for row in data["rows"]:
        if row["period"] == "2026-02" and row["channel"] == "Маркетплейс":
            # Make four copies of the marketplace cohort while preserving its share.
            row = {**row, **{key: 4 * row[key] for key in COUNTS}}
        rows.append(row)
    return {**data, "rows": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=PERIODS, default="february", help="набор данных")
    parser.add_argument("--json", action="store_true", help="показать результат в JSON")
    args = parser.parse_args()
    data = load_json(ROOT / "data.json")
    if args.case == "equal-volume":
        data = with_equal_february_volumes(data)

    breakdown = get_return_breakdown(data, PERIODS[args.case])
    mean = mean_channel_shares(breakdown)
    if args.json:
        print(json.dumps({"breakdown": breakdown, "mean": mean}, ensure_ascii=False, indent=2))
        return

    unit = breakdown["unit"]
    print(f"{args.case}, {breakdown['period']}")
    for row in breakdown["channels"]:
        value = row["status"] if row["value"] is None else f"{row['value']}{unit}"
        print(f"  {row['channel']}: {row['numerator']} / {row['denominator']} → {value}")
    total = breakdown["pooled"]
    pooled_value = breakdown["status"] if total is None else total["status"]
    if total is not None and total["value"] is not None:
        pooled_value = f"{total['numerator']} / {total['denominator']} → {total['value']}{unit}"
    mean_value = mean["status"] if mean["value"] is None else f"{mean['value']}{unit}"
    print(f"Среднее долей: {mean_value}")
    print(f"Доля по всем заказам: {pooled_value}")


if __name__ == "__main__":
    main()
