"""Compare reusing field checks with revalidating an order under current rules."""

import argparse
import json
from pathlib import Path

import chain
from previous_version import order_versions
from restore_with_correction import compare as restore_order


def compare(before, unchanged=False):
    current = before
    current_version = "v1"
    if not unchanged:
        current = {**before, "sizes": [size for size in before["sizes"] if size != "A4"]}
        current_version = "v2"
    chain.check_policy(current)

    pending = restore_order(
        order_versions(), {"option": 1, "copies": 250}, before
    )["amended"]
    # M6 has already been interpreted as a correction to the quantity.
    fields = {**pending["fields"], "copies": 180}

    problems = dict(pending["validation"]["problems"])
    problems.pop("copies", None)
    problem = chain.quantity_problem(fields["copies"], current)
    if problem is not None:
        problems["copies"] = problem
    reuse = chain.validation_result(problems)
    recheck = chain.validate_fields(fields, current)

    return {
        "policies": {
            "before": {"version": "v1", "sizes": before["sizes"]},
            "current": {"version": current_version, "sizes": current["sizes"]},
        },
        "pending": pending,
        "reuse": {
            "fields": fields,
            "checked_fields": ["copies"],
            "reused_fields": ["layout", "size"],
            "validation": reuse,
            "draft": chain.render_reply(fields, reuse),
        },
        "recheck": {
            "fields": fields,
            "checked_fields": list(chain.FIELDS),
            "reused_fields": [],
            "validation": recheck,
            "draft": chain.render_reply(fields, recheck),
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--unchanged", action="store_true", help="keep the original rules")
    parser.add_argument("--json", action="store_true", help="print both traces as JSON")
    args = parser.parse_args()
    policy = chain.read_object(Path(__file__).with_name("policy.json"))
    chain.check_policy(policy)

    report = compare(policy, unchanged=args.unchanged)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return

    for moment, revision in report["policies"].items():
        print(f"{moment}: {revision['version']} ({', '.join(revision['sizes'])})")
    print(f"После M5: {report['pending']['draft']}")
    print("M6: Тогда 180.")
    for strategy in ("reuse", "recheck"):
        result = report[strategy]
        print(f"{strategy}: {result['validation']['decision']}")
        print(f"  Проверены поля: {', '.join(result['checked_fields'])}")
        print(f"  {result['draft']}")


if __name__ == "__main__":
    main()
