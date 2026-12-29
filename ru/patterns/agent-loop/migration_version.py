"""Recover one missing catalog version from a local migration journal."""

import argparse
import json
from copy import deepcopy

from experiment import nonempty, valid_record
from missing_version import catalog
from versioned_catalog import START

POLICIES = ("stop", "migration")


def event(event_id, from_version, to_version, table_id):
    return {
        "id": event_id, "card_id": "C-10",
        "from": "sales_daily", "from_version": from_version,
        "to": "orders_day", "to_version": to_version, "table_id": table_id,
    }


def snapshot(events, actual_id="tbl_742"):
    cards = catalog("tbl_951")
    cards[("orders_day", "v2")]["table_id"] = actual_id
    return {"catalog": cards, "journal": {"sales_daily": events}}


M41 = event("M-41", "v1", "v2", "tbl_742")
CASES = {
    "T13": snapshot([M41]),
    "T14": snapshot([event("M-42", "v0", "v3", "tbl_951")]),
    "T15": snapshot([M41, event("M-43", "v1", "v3", "tbl_951")]),
    "T16": snapshot([M41], actual_id="tbl_951"),
}


def inspect_events(events, card, name, version):
    """Return links or a blocking defect. Never filter out a broken supersession."""
    source = {"card_id": card["id"], "from": name, "from_version": version}
    links = []
    for row in events:
        if not isinstance(row, dict):
            return [], {"field": "event"}
        # A known different source is irrelevant, even if its destination is broken.
        if any(nonempty(row.get(k)) and row[k] != v for k, v in source.items()):
            continue

        # Keep the cancellation visible even if the new address is unusable.
        identity = {"id": row.get("id")}
        if "supersedes" in row:
            identity["supersedes"] = row["supersedes"]
            if not nonempty(row["supersedes"]) or row["supersedes"] == row.get("id"):
                return [], {**identity, "field": "supersedes"}
        for field in (*source, "id", "to", "to_version", "table_id"):
            if not nonempty(row.get(field)):
                return [], {**identity, "field": field}
        if row["to"] != card["next"]:
            return [], {**identity, "field": "to"}
        links.append(row)
    return links, None


def execute(read_catalog, read_journal, policy, budget=3, *, choose_link=None):
    if policy not in POLICIES or type(budget) is not int or not 1 <= budget <= 9:
        raise ValueError("Expected a known policy and a budget of 1–9 reads")
    trace = []

    def finish(reason, pending=None, target=None, evidence=None):
        return {
            "calls": len(trace), "reason": reason, "confirmed": target is not None,
            "target": target, "pending": pending, "evidence": evidence or [], "trace": trace,
        }

    name, version = START
    card = read_catalog(name, version)
    trace.append({"tool": "catalog", "name": name, "version": version, "record": card})
    if card is None:
        return finish("missing")
    # This exercise starts from a redirect whose name, but not version, is known.
    if not (
        valid_record("catalog", name, card) and card["type"] == "moved"
        and nonempty(card.get("next")) and "next_version" not in card
    ):
        return finish("invalid")
    if policy == "stop":
        return finish("missing_version", pending={
            "tool": "catalog", "name": card["next"], "version": None,
        })

    journal = {"tool": "journal", "name": name}
    if len(trace) == budget:
        return finish("budget", pending=journal)
    events = read_journal(name)
    step = {**journal, "events": events, "matches": []}
    trace.append(step)
    if not isinstance(events, list):
        return finish("invalid")
    links, defect = inspect_events(events, card, name, version)
    if defect:
        step["invalid_event"] = defect
        return finish("invalid")
    step["matches"] = [row["id"] for row in links]
    if not links:
        return finish("no_match")
    if len(links) == 1:
        link = links[0]
    else:
        link = choose_link(links) if choose_link is not None else None
        if link is None:
            return finish("ambiguous")
        step["selected"] = link["id"]

    destination = {"tool": "catalog", "name": link["to"], "version": link["to_version"]}
    if len(trace) == budget:
        return finish("budget", pending=destination)
    table = read_catalog(link["to"], link["to_version"])
    trace.append({**destination, "record": table})
    if table is None:
        return finish("missing")
    if not valid_record("catalog", link["to"], table) or table["type"] != "table":
        return finish("invalid")
    if table["table_id"] != link["table_id"]:
        return finish("table_mismatch")
    return finish(
        "found",
        target={"name": link["to"], "version": link["to_version"], "table_id": table["table_id"]},
        evidence=[card["id"], link["id"], table["id"]],
    )


def compare(case_id=None, budget=3):
    results = []
    for key in [case_id] if case_id else CASES:
        case = CASES[key]

        def read_catalog(name, version):
            return deepcopy(case["catalog"].get((name, version)))

        def read_journal(name):
            return deepcopy(case["journal"].get(name, []))

        row = {"id": key}
        for policy in POLICIES:
            row[policy] = execute(read_catalog, read_journal, policy, budget)
        results.append(row)
    return {"budget": budget, "results": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASES)
    parser.add_argument("--budget", type=int, choices=range(1, 10), default=3)
    parser.add_argument("--json", action="store_true", help="include raw cards and migration events")
    args = parser.parse_args()
    result = compare(args.case, args.budget)
    if args.json:
        print(json.dumps(result, indent=2))
        return
    print(f"Read limit per policy: {args.budget}")
    for row in result["results"]:
        for policy in POLICIES:
            run = row[policy]
            print(f"{row['id']} {policy}: {run['reason']}, reads={run['calls']}")
            if run["target"]:
                target = run["target"]
                print(f"  {target['name']} {target['version']} ({target['table_id']})")
                print(f"  Evidence: {' -> '.join(run['evidence'])}")
            if run["pending"]:
                step = run["pending"]
                version = step.get("version") or "?"
                suffix = f" {version}" if step["tool"] == "catalog" else ""
                print(f"  Not read: {step['tool']} {step['name']}{suffix}")


if __name__ == "__main__":
    main()
