"""Compare restoring an earlier order with applying one edit to that order."""

import argparse
import json
from pathlib import Path

import chain
from previous_version import offered_versions, order_versions


def compare(versions, reply, policy):
    options = offered_versions(versions)
    option = reply["option"]
    if not 1 <= option <= len(options):
        raise ValueError("The reply must select an offered option")

    base_version, original_fields = options[option - 1]
    amended_fields = {**original_fields, "copies": reply["copies"]}
    candidates = {"snapshot": dict(original_fields), "amended": amended_fields}

    report = {"input": reply}
    for strategy, fields in candidates.items():
        validation = chain.validate_fields(fields, policy)
        report[strategy] = {
            "base_version": base_version,
            "fields": fields,
            "kept_requested_copies": fields["copies"] == reply["copies"],
            "validation": validation,
            "draft": chain.render_reply(fields, validation),
        }
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--copies", type=int, default=100, help="override the requested quantity")
    parser.add_argument("--json", action="store_true", help="print both traces as JSON")
    args = parser.parse_args()
    policy = chain.read_object(Path(__file__).with_name("policy.json"))
    chain.check_policy(policy)

    # Recorded extraction of the option number and the one field the customer edits.
    reply = {"option": 1, "copies": args.copies}
    report = compare(order_versions(), reply, policy)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return

    print(f"M5: Первый вариант, но тираж {reply['copies']}.")
    for strategy in ("snapshot", "amended"):
        run = report[strategy]
        fields = run["fields"]
        decision = run["validation"]["decision"]
        print(f"{strategy}: {run['base_version']} → {fields['layout']}, "
              f"{fields['size']} × {fields['copies']}, {decision}")
        print(f"  {run['draft']}")


if __name__ == "__main__":
    main()
