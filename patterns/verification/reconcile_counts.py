"""Compare a provisional calculation with a stop for registry reconciliation."""

import argparse
import json

from experiment import calculate, formatted, load

PERIODS = ("before", "after")
FIELDS = ("orders", "returns")


def differences(register, summary):
    issues = []
    for period in PERIODS:
        for field in FIELDS:
            left = register[period].get(field)
            right = summary[period].get(field)
            if any(value is not None and type(value) is not int for value in (left, right)):
                code = "invalid_count"
            elif left is None:
                code = "missing_register"
            elif right is None:
                code = "missing_summary"
            elif left != right:
                code = "mismatch"
            else:
                continue
            issues.append({
                "code": code, "period": period, "field": field,
                "register": left, "summary": right,
            })
    return issues


def needs_reconciliation(error=None):
    return {"status": "needs_reconciliation", "figures": None, "assumptions": [], "error": error}


def recalculate(table, status, assumptions):
    try:
        values = calculate(table)
    except ValueError as exc:
        return needs_reconciliation(str(exc))
    figures = {key: None if value is None else formatted(value) for key, value in values.items()}
    return {"status": status, "figures": figures, "assumptions": assumptions, "error": None}


def calculate_provisionally(register, issues):
    table = {period: register[period].copy() for period in PERIODS}
    assumptions = []
    for issue in issues:
        period, field = issue["period"], issue["field"]
        if issue["code"] == "mismatch":
            choice = "prefer_register"
        elif issue["code"] == "missing_register" and field == "orders" and issue["summary"] is not None:
            table[period][field] = issue["summary"]
            choice = "use_summary_orders"
        else:
            return needs_reconciliation()
        assumptions.append({"period": period, "field": field, "choice": choice, "used": table[period][field]})
    return recalculate(table, "provisional", assumptions)


def compare(register, summary):
    issues = differences(register, summary)
    if not issues:
        checked = recalculate(register, "verified", [])
        return {"issues": issues, "results": {"assumption": checked, "stop": checked}}
    return {
        "issues": issues,
        "results": {
            "assumption": calculate_provisionally(register, issues),
            "stop": needs_reconciliation(),
        },
    }


def evaluate(cases, expected):
    rows = []
    for case in cases:
        report = compare(case["register"], case["summary"])
        for outcome in report["results"].values():
            figures = outcome["figures"]
            outcome["matches_confirmed"] = None if figures is None else figures == expected[case["id"]]
        rows.append({**case, **report})

    totals = {}
    for mode in ("assumption", "stop"):
        outcomes = [row["results"][mode] for row in rows]
        metrics = {
            status: sum(outcome["status"] == status for outcome in outcomes)
            for status in ("verified", "provisional", "needs_reconciliation")
        }
        provisional = [outcome for outcome in outcomes if outcome["status"] == "provisional"]
        metrics["provisional_matches"] = sum(outcome["matches_confirmed"] is True for outcome in provisional)
        metrics["provisional_mismatches"] = sum(outcome["matches_confirmed"] is False for outcome in provisional)
        totals[mode] = metrics
    return {"cases": rows, "totals": totals}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", help="compare only this case")
    parser.add_argument("--after-check", action="store_true", help="use the new reconciled source snapshots")
    parser.add_argument("--json", action="store_true", help="include sources, decisions and figures as JSON")
    args = parser.parse_args()
    snapshot = "after_check" if args.after_check else "initial"
    filename = "reconciliation_after.json" if args.after_check else "reconciliation_cases.json"
    cases = load(filename)["cases"]
    if args.case is not None:
        cases = [case for case in cases if case["id"] == args.case]
        if not cases:
            parser.error(f"No matching case: {args.case}")
    expected = load("reconciliation_reference.json")["expected"]
    report = {"snapshot": snapshot, **evaluate(cases, expected)}
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return
    print(report["snapshot"])
    for row in report["cases"]:
        print(row["id"])
        for mode, outcome in row["results"].items():
            print(f"  {mode}: {outcome['status']}; figures={outcome['figures']}")
    for mode, metrics in report["totals"].items():
        print(f"{mode}: " + ", ".join(f"{key}={value}" for key, value in metrics.items()))


if __name__ == "__main__":
    main()
