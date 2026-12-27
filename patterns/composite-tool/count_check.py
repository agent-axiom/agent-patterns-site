"""Chapter 5. Can the marketplace row complete F2?"""

import argparse
import json

from experiment import ROOT, calculate, load_json
from validate_breakdown import batch_for_case, request_for, validate_breakdown


# (orders with a return, delivered orders), or no matching row.
CASES = {
    "missing": None,
    "zero": (0, 0),
    "one-without-delivery": (1, 0),
    "excess": (21, 20),
    "negative": (-1, 20),
    "boolean": (True, 20),
    "fractional": (6.0, 20),
    "valid": (6, 20),
}


def unchecked_total(data, rows, request):
    """Deliberately skip row checks to show what a plausible total can hide."""
    counts = {
        "channel": "Все каналы",
        "returned": sum(row["returned"] for row in rows),
        "delivered": sum(row["delivered"] for row in rows),
    }
    definition = data["definitions"]["return_rate"]
    report = calculate(
        [counts], data["units"][definition["unit_id"]], request["period"], "total",
        request["snapshot"], request["version"], definition["numerator"],
        definition["denominator"],
    )
    return report["values"][0]


def run(data, case):
    request = request_for(data)
    batch = batch_for_case(data, "F2")
    candidates = [batch[0]]  # R1. R2 and R3 are outside the request.
    r4 = None
    if CASES[case] is not None:
        returned, delivered = CASES[case]
        r4 = {"returned": returned, "delivered": delivered}
        row = {**batch[1], "receipt": "R4", "snapshot": request["snapshot"], **r4}
        batch.append(row)
        candidates.append(row)

    checked = validate_breakdown(data, batch)
    return {
        "r4": r4,
        "unchecked": unchecked_total(data, candidates, request),
        "status": checked["status"],
        "error": checked.get("error"),
        "overall": checked["overall"],
    }


def format_rate(row):
    return f"{row['numerator']} / {row['denominator']} → {row['value']:g}%"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASES, help="Run one case")
    parser.add_argument("--json", action="store_true", help="Show both outcomes as JSON")
    args = parser.parse_args()
    data = load_json(ROOT / "data.json")
    selected = (args.case,) if args.case else CASES
    results = {case: run(data, case) for case in selected}
    if args.json:
        print(json.dumps(results, ensure_ascii=False, indent=2))
        return
    for case, result in results.items():
        row = result["r4"]
        counts = "missing" if row is None else f"{row['returned']} / {row['delivered']}"
        print(f"{case} · R4: {counts}")
        print("  unchecked:", format_rate(result["unchecked"]))
        answer = result["status"]
        if result["error"]:
            error = result["error"]
            answer += f" ({error['receipt']}, {error['field']}, {error['reason']})"
        elif result["overall"]:
            answer += " " + format_rate(result["overall"])
        print("  checked:", answer)


if __name__ == "__main__":
    main()
