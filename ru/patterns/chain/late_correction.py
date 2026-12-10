"""Replay structured corrections arriving between field extraction and validation."""

import argparse
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

import chain


@dataclass(frozen=True)
class Message:
    id: str
    changes: dict
    # The form keeps old values mentioned for reference separate from edits.
    mentions: dict = field(default_factory=dict)


CASES = {
    "L1": (
        Message("M1", {"layout": "M-207", "size": "A4", "copies": 120}),
        Message("M2", {"copies": 80}, {"copies": 120}),
        Message("M3", {"size": "A5"}, {"copies": 120}),
    ),
    "L2": (
        Message("M1", {"layout": "M-900", "size": "A5", "copies": 250}),
        Message("M2", {"copies": 240}, {"copies": 250}),
    ),
}

# Independent references for each validated snapshot; unseen by both strategies.
# Tuples follow chain.FIELDS: layout, size, copies.
EXPECTED = {
    ("L1", "M2"): (
        ("M-207", "A4", 80), ("M1", "M1", "M2"), (),
        "К проверке: макет M-207, формат A4, тираж 80 экз.",
    ),
    ("L1", "M3"): (
        ("M-207", "A5", 80), ("M1", "M3", "M2"), (),
        "К проверке: макет M-207, формат A5, тираж 80 экз.",
    ),
    ("L2", "M2"): (
        ("M-900", "A5", 240), ("M1", "M1", "M2"), ("layout", "copies"),
        "Уточните: макет, тираж.",
    ),
}


def extract_fields(history, names):
    """Resolve each named field from the newest message that actually set it."""
    result = {}
    for name in names:
        for message in reversed(history):
            if name in message.changes:
                result[name] = {"value": message.changes[name], "source": message.id}
                break
        else:
            result[name] = {"value": None, "source": None}
    return result


def make_snapshot(state, policy, version, extracted):
    values = {name: item["value"] for name, item in state.items()}
    sources = {name: item["source"] for name, item in state.items()}
    validation = chain.validate_fields(values, policy)
    return {
        "after": version, "extracted": list(extracted), "values": values,
        "sources": sources, "requested_fields": validation["requested_fields"],
        "reply": chain.render_reply(values, validation),
    }


def replay(messages, policy, strategy):
    # The first correction arrives after M1 is extracted but before validation.
    state = extract_fields(messages[:1], chain.FIELDS)
    snapshots = []
    for index, correction in enumerate(messages[1:], start=1):
        history = messages[: index + 1]
        names = chain.FIELDS if strategy == "full" else tuple(correction.changes)
        state.update(extract_fields(history, names))
        snapshots.append(make_snapshot(state, policy, correction.id, names))
    return {
        "snapshots": snapshots,
        "work": {
            "initial_fields": len(chain.FIELDS),
            "reextracted_fields": sum(len(s["extracted"]) for s in snapshots),
            "validations": len(snapshots), "drafts": len(snapshots),
        },
    }


def agrees_with_reference(case_id, snapshot):
    actual = (
        tuple(snapshot["values"][f] for f in chain.FIELDS),
        tuple(snapshot["sources"][f] for f in chain.FIELDS),
        tuple(snapshot["requested_fields"]), snapshot["reply"],
    )
    return actual == EXPECTED[case_id, snapshot["after"]]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASES, help="show one correction sequence")
    parser.add_argument("--json", action="store_true", help="print the full trace")
    args = parser.parse_args()
    policy = chain.read_object(Path(chain.__file__).with_name("policy.json"))
    chain.check_policy(policy)
    report = {}
    all_passed = True
    for case_id in ([args.case] if args.case else CASES):
        messages = CASES[case_id]
        row = {"messages": [asdict(m) for m in messages]}
        report[case_id] = row
        for strategy in ("full", "selective"):
            run = replay(messages, policy, strategy)
            row[strategy] = run
            for snapshot in run["snapshots"]:
                passed = agrees_with_reference(case_id, snapshot)
                snapshot["matches_expected"] = passed
                all_passed = all_passed and passed
                if not args.json:
                    print(f"{case_id} {strategy} {snapshot['after']} | "
                          f"extracted={','.join(snapshot['extracted'])}")
                    print("  " + ", ".join(
                        f"{f}={snapshot['values'][f]}@{snapshot['sources'][f]}"
                        for f in chain.FIELDS
                    ))
                    print(f"  {snapshot['reply']}  [{'OK' if passed else 'FAIL'}]")
            if not args.json:
                print(f"  work: {run['work']}")
        if case_id == "L2":
            # Negative control: process M2 with the obsolete extraction from M1.
            stale_state = extract_fields(messages[:1], chain.FIELDS)
            stale = make_snapshot(stale_state, policy, "M2", ())
            stale["matches_expected"] = agrees_with_reference(case_id, stale)
            stale["same_reply"] = stale["reply"] == row["full"]["snapshots"][0]["reply"]
            row["stale_control"] = stale
            all_passed = all_passed and stale["same_reply"] and not stale["matches_expected"]
            if not args.json:
                print(f"L2 stale control | copies={stale['values']['copies']}@"
                      f"{stale['sources']['copies']}, same_reply={stale['same_reply']}, "
                      f"matches_expected={stale['matches_expected']}")
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if all_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
