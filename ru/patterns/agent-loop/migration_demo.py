"""Browser exercise generated from the two journal readers, with no model calls."""

import argparse
import json

import paged_migration
import superseded_migration


def bundle():
    rows = []
    for case in ("T17", "T20", "T21"):
        if case == "T17":
            lab, policy = superseded_migration, "supersession"
        else:
            lab, policy = paged_migration, "complete"
        variants = ("original",) if case == "T21" else superseded_migration.VARIANTS
        for variant in variants:
            run = lab.compare(case, variant=variant)["results"][0][policy]
            command = f"python3 {lab.__name__}.py --case {case}"
            if variant != "original":
                command += f" --event {variant}"
            rows.append({"case": case, "event": variant, "command": command, "result": run})
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", action="store_true", help="Generate the browser dataset")
    args = parser.parse_args()
    if args.bundle:
        print(json.dumps(bundle()))
    else:
        for row in bundle():
            print(row["command"], "→", row["result"]["reason"])
