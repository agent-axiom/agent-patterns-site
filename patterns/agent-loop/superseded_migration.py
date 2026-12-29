"""Choose the last migration or require an explicit replacement. Offline replay."""

import argparse
import json
from copy import deepcopy
from functools import partial

from migration_version import event, execute, snapshot

POLICIES = ("latest", "supersession")
VARIANTS = ("original", "no-table-id", "no-version", "other-source")
OLD = {**event("M-41", "v1", "v2", "tbl_742"), "seq": 10}
NEW = {**event("M-43", "v1", "v3", "tbl_951"), "seq": 20}
CASES = {
    "T17": snapshot([OLD, {**NEW, "supersedes": "M-41"}]),
    "T18": snapshot([NEW, OLD]),  # The journal can return the batch in either order.
    "T19": snapshot([OLD, {**NEW, "supersedes": "M-42"}]),
}


def change_replacement(row, variant):
    """Alter M-43 in a private snapshot. Never modify the shared fixtures."""
    if variant not in VARIANTS:
        raise ValueError(variant)
    if variant in ("no-table-id", "other-source"):
        del row["table_id"]
    if variant == "no-version":
        del row["to_version"]
    if variant == "other-source":
        row["from_version"] = "v0"


def choose_pair(events, policy):
    """The executor has already checked that both events match the source link."""
    if len(events) != 2 or any(type(row.get("seq")) is not int for row in events):
        return None
    earlier, later = sorted(events, key=lambda row: row["seq"])
    if earlier["seq"] == later["seq"] or earlier["id"] == later["id"]:
        return None
    if earlier.get("supersedes") == later["id"]:
        return None
    if policy == "latest" or later.get("supersedes") == earlier["id"]:
        return later
    return None


def compare(case_id=None, budget=3, *, variant="original", reverse=False):
    if variant != "original" and case_id != "T17":
        raise ValueError("Changing M-43 requires T17")
    results = []
    for case in [case_id] if case_id is not None else CASES:
        fixture = deepcopy(CASES[case])
        if reverse:
            fixture["journal"]["sales_daily"].reverse()
        if variant != "original":
            replacement = next(r for r in fixture["journal"]["sales_daily"] if r["id"] == "M-43")
            change_replacement(replacement, variant)

        def read_catalog(name, version):
            return deepcopy(fixture["catalog"].get((name, version)))

        def read_journal(name):
            return deepcopy(fixture["journal"].get(name, []))

        row = {"id": case}
        for policy in POLICIES:
            result = execute(
                read_catalog, read_journal, "migration", budget,
                choose_link=partial(choose_pair, policy=policy),
            )
            # The time-only policy checks the destination but cannot vouch for
            # the selection between two rival events.
            result["candidate"] = None
            if policy == "latest" and result["target"]:
                result["candidate"] = result["target"]
                result.update(reason="candidate", confirmed=False, target=None, evidence=[])
            row[policy] = result
        results.append(row)
    return {"budget": budget, "results": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASES)
    parser.add_argument("--event", choices=VARIANTS, default="original", help="Change M-43 in T17")
    parser.add_argument("--budget", type=int, choices=range(1, 10), default=3)
    parser.add_argument("--reverse", action="store_true",
                        help="reverse journal delivery order without changing seq or supersedes")
    parser.add_argument("--json", action="store_true", help="include raw events and selected IDs")
    args = parser.parse_args()
    if args.event != "original" and args.case != "T17":
        parser.error("Use --case T17 to change M-43")
    result = compare(args.case, args.budget, variant=args.event, reverse=args.reverse)
    if args.json:
        print(json.dumps(result, indent=2))
        return
    print(f"Read limit per policy: {args.budget}")
    for row in result["results"]:
        for policy in POLICIES:
            run = row[policy]
            print(f"{row['id']} {policy}: {run['reason']}, reads={run['calls']}")
            table = run["target"] or run["candidate"]
            if table:
                print(f"  {table['name']} {table['version']} ({table['table_id']})")
            if run["evidence"]:
                print(f"  Evidence: {' -> '.join(run['evidence'])}")


if __name__ == "__main__":
    main()
