"""Compare processing a clarification alone with applying it to the pending order."""

import argparse
import json
from pathlib import Path

import chain
import restore_with_correction
from previous_version import order_versions


def compare(copies, policy):
    pending = restore_with_correction.compare(
        order_versions(), {"option": 1, "copies": 250}, policy
    )["amended"]

    # Both branches get the same recorded extraction from M6.
    patch = {"copies": copies}
    empty_fields = dict.fromkeys(chain.FIELDS)
    candidates = {
        "reply_only": {**empty_fields, **patch},
        "with_pending": {**pending["fields"], **patch},
    }

    report = {"pending": pending, "input": patch}
    for strategy, fields in candidates.items():
        validation = chain.validate_fields(fields, policy)
        report[strategy] = {
            "fields": fields,
            "validation": validation,
            "draft": chain.render_reply(fields, validation),
        }
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--copies", type=int, default=180, help="override the quantity in M6")
    parser.add_argument("--json", action="store_true", help="print both traces as JSON")
    args = parser.parse_args()
    policy = chain.read_object(Path(__file__).with_name("policy.json"))
    chain.check_policy(policy)
    report = compare(args.copies, policy)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return

    print(f"После M5: {report['pending']['draft']}")
    print(f"M6: Тогда {args.copies}.")
    for strategy in ("reply_only", "with_pending"):
        result = report[strategy]
        print(f"{strategy}: {result['validation']['decision']}")
        print(f"  {result['draft']}")


if __name__ == "__main__":
    main()
