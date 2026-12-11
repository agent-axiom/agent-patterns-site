"""Replay a silent page edit or a correction to the original R2 audience."""

import argparse
import json

import late_correction
from experiment import ROOT

POLICIES = ("silent", "explicit")
# All four opened v1. Replay the same observation window after v2 goes live.
AUDIENCE = ("A", "B", "C", "D")
REOPENED = {"A"}
NOTICE_EVENTS = {
    "A": "delivered_unread",
    "B": "opened",
    "C": "failed",
    "D": "delivered_unread",
}


def correction_for(original, page):
    target = "API-41"
    replacement = page["report"][target]
    return {
        "target": target,
        "from_version": original["version"],
        "to_version": page["version"],
        "old_text": original["report"][target]["text"],
        "replacement_text": replacement["text"],
        "evidence": replacement["evidence"].copy(),
    }


def replay(correction):
    readers = {}
    for reader in AUDIENCE:
        notice = NOTICE_EVENTS[reader] if correction else "not_sent"
        via = []
        if reader in REOPENED:
            via.append("page")
        if notice == "opened":
            via.append("notice")
        readers[reader] = {"reopened": reader in REOPENED, "notice": notice, "via": via}

    # Count each reader once, even if they opened both the page and the notice.
    # An open event is not evidence that the reader understood the correction.
    observed = [reader for reader, state in readers.items() if state["via"]]
    events = [state["notice"] for state in readers.values()]
    return {
        "correction": correction,
        "attempts": sum(event != "not_sent" for event in events),
        "delivered": sum(event in ("opened", "delivered_unread") for event in events),
        "opened": events.count("opened"),
        "observed": observed,
        "coverage": {"observed": len(observed), "total": len(AUDIENCE)},
        "readers": readers,
    }


def compare(data, policies):
    snapshots = late_correction.compare(data, 120)
    original = snapshots["early"]
    page = snapshots["all"]
    result = {
        "case": snapshots["case"],
        "reads": page["reads"],
        "audience": list(AUDIENCE),
        "original": {
            "version": "v1", "published_ms": original["published_ms"], "report": original["report"],
        },
        "page": {"version": "v2", "published_ms": page["published_ms"], "report": page["report"]},
    }
    for policy in policies:
        correction = correction_for(result["original"], result["page"]) if policy == "explicit" else None
        result[policy] = replay(correction)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--policy", choices=POLICIES, help="run only one policy")
    parser.add_argument("--json", action="store_true", help="include the reports and notice as JSON")
    args = parser.parse_args()
    data = json.loads((ROOT / "data.json").read_text(encoding="utf-8"))
    policies = [args.policy] if args.policy else POLICIES
    result = compare(data, policies)
    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return
    print(f"R2: journal reads={result['reads']}. All original readers opened v1.")
    for key in ("original", "page"):
        version = result[key]
        item = version["report"]["API-41"]
        print(f"{version['version']} [{', '.join(item['evidence'])}] {item['text']}")
    for policy in policies:
        row = result[policy]
        coverage = row["coverage"]
        print(
            f"{policy}: attempts={row['attempts']}, delivered={row['delivered']}, "
            f"opened={row['opened']}, observed={coverage['observed']}/{coverage['total']}"
        )
        for reader, state in row["readers"].items():
            via = ", ".join(state["via"]) or "-"
            print(f"  {reader}: notice={state['notice']}, via={via}")


if __name__ == "__main__":
    main()
