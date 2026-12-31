"""Follow the first matching migration or finish reading the journal. Offline."""

import argparse
import json
from copy import deepcopy

from experiment import nonempty, valid_record
from migration_version import inspect_events
from missing_version import catalog
from superseded_migration import NEW, OLD, VARIANTS, change_replacement, choose_pair
from versioned_catalog import START, moved

POLICIES = ("first", "complete")


def pages(first, second=None):
    result = {None: {"events": [first], "next_cursor": None}}
    if second is not None:
        result[None]["next_cursor"] = "p2"
        result["p2"] = {"events": [second], "next_cursor": None}
    return result


def weekly(version, replaces=True):
    start = ("orders_week", "v1")
    cards = {
        start: moved("C-50", "sales_week", "v1"),
        ("sales_week", "v1"): {"id": "C-60", "type": "moved", "next": "orders_week"},
        ("orders_week", "v2"): {"id": "C-70", "type": "table", "table_id": "tbl_820"},
        ("orders_week", "v3"): {"id": "C-80", "type": "table", "table_id": "tbl_830"},
    }
    source = {"card_id": "C-60", "from": "sales_week", "from_version": "v1", "to": "orders_week"}
    first = {**source, "id": "M-71", "seq": 10, "to_version": "v2", "table_id": "tbl_820"}
    second = {**source, "id": "M-73", "seq": 20, "to_version": version, "table_id": "tbl_830"}
    if replaces:
        second["supersedes"] = "M-71"
    return start, cards, {"sales_week": pages(first, second)}


CASES = {
    "T20": (START, catalog("tbl_951"), {"sales_daily": pages(OLD, {**NEW, "supersedes": "M-41"})}),
    "T21": (START, catalog("tbl_951"), {"sales_daily": pages(OLD)}),
    "T22": weekly("v3"),
    "T23": weekly("v1"),
    "T24": weekly("v3", replaces=False),
}


def execute(start, read_card, read_page, policy, budget):
    """Follow explicit links, resolve one missing version, then verify the table."""
    if policy not in POLICIES or type(budget) is not int or not 1 <= budget <= 9:
        raise ValueError("Expected a known policy and a budget of 1–9 reads")
    trace = []
    visited = set()

    def finish(reason, pending=None, target=None, candidate=None):
        return {
            "reason": reason, "calls": len(trace), "confirmed": target is not None,
            "target": target, "candidate": candidate, "pending": pending, "trace": trace,
        }

    name, version = start
    link = None
    provisional = False
    while True:
        request = {"tool": "catalog", "name": name, "version": version}
        if (name, version) in visited:
            return finish("cycle")
        if len(trace) == budget:
            return finish("budget", pending=request)
        card = read_card(name, version)
        trace.append({**request, "record": card})
        visited.add((name, version))
        if card is None:
            return finish("missing")
        if not valid_record("catalog", name, card):
            return finish("invalid")
        if card["type"] == "table":
            if link and card["table_id"] != link["table_id"]:
                return finish("table_mismatch")
            table = {"name": name, "version": version, "table_id": card["table_id"]}
            if provisional:
                return finish("candidate", candidate=table)
            return finish("found", target=table)
        if link or not nonempty(card.get("next")):
            return finish("invalid")
        if "next_version" in card:
            if not nonempty(card["next_version"]):
                return finish("invalid")
            name, version = card["next"], card["next_version"]
            continue

        cursor = None
        seen_cursors = set()
        links = []
        while True:
            request = {"tool": "journal", "name": name, "cursor": cursor}
            if len(trace) == budget:
                return finish("budget", pending=request)
            page = read_page(name, cursor)
            trace.append({**request, "page": page})
            seen_cursors.add(cursor)
            if not isinstance(page, dict) or not isinstance(page.get("events"), list):
                return finish("invalid")
            batch, defect = inspect_events(page["events"], card, name, version)
            if defect:
                trace[-1]["invalid_event"] = defect
                return finish("invalid")
            links.extend(batch)
            if "next_cursor" not in page:
                return finish("invalid")
            cursor = page["next_cursor"]
            if cursor is None:
                break
            if not nonempty(cursor):
                return finish("invalid")
            # A broken continuation invalidates the page even for the first match.
            if cursor in seen_cursors:
                return finish("cursor_cycle")
            if policy == "first" and links:
                provisional = True
                break

        if not links:
            return finish("no_match")
        if policy == "first" or len(links) == 1:
            link = links[0]
            provisional = provisional or len(links) > 1
        else:
            link = choose_pair(links, "supersession")
            if link is None:
                return finish("ambiguous")
        trace[-1]["selected"] = link["id"]
        name, version = link["to"], link["to_version"]


def compare(case_id=None, budget=4, *, variant="original"):
    if variant != "original" and case_id != "T20":
        raise ValueError("Changing M-43 requires T20")
    results = []
    for key in [case_id] if case_id else CASES:
        start, cards, journal = deepcopy(CASES[key])
        if variant != "original":
            change_replacement(journal["sales_daily"]["p2"]["events"][0], variant)

        def read_card(name, version):
            return cards.get((name, version))

        def read_page(name, cursor):
            return journal.get(name, {}).get(cursor)

        row = {"id": key}
        for policy in POLICIES:
            row[policy] = execute(start, read_card, read_page, policy, budget)
        results.append(row)
    return {"budget": budget, "results": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASES)
    parser.add_argument("--event", choices=VARIANTS, default="original", help="Change M-43 in T20")
    parser.add_argument("--budget", type=int, choices=range(1, 10), default=4)
    parser.add_argument("--json", action="store_true", help="show cards, pages and pending reads")
    args = parser.parse_args()
    if args.event != "original" and args.case != "T20":
        parser.error("Use --case T20 to change M-43")
    result = compare(args.case, args.budget, variant=args.event)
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
            if run["pending"]:
                step = run["pending"]
                address = step.get("version") or step.get("cursor") or "first page"
                print(f"  Not read: {step['tool']} {step['name']} {address}")


if __name__ == "__main__":
    main()
