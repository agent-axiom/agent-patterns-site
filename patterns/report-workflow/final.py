"""July handover. Run python3 final.py or replay decisions with --picks."""

import argparse
from copy import deepcopy
import json
import sys

from experiment import ROOT, Meter, Registry, assess, indexed_report, read, read_channel, same_content
from exports import resolve


# Two complete July exports arrived in the order B, A. The catalogue costs one read.
DOCS = {"S": ("site", 58), "B": ("market", 21), "A": ("market", 24)}
CASES = {
    "F1": ({"A": "M0", "B": "A"}, "approve"),
    "F2": ({"A": "M0", "B": "M0"}, "approve"),
    "F3": ({"A": "B", "B": "M0"}, "refuse"),
    "F4": ({"A": "B", "B": "M0"}, "approve"),
}
# Only the evaluator uses these expectations.
GOALS = {"F1": ("B", 21, 79), "F2": None, "F3": "refuse", "F4": ("A", 24, 82)}


def grade(case, row):
    goal = GOALS[case]
    if goal is None:
        correct = (row["result"] == "hold" and not row["registry"]
                   and row["parents"] == {"A": "M0", "B": "M0"}
                   and row["pending"] == {"A": 24, "B": 21})
        return correct, False
    source, count, total = ("A", 24, 82) if goal == "refuse" else goal
    expected = {"period": "2027-07", "missing": [], "total": total,
                "lines": [{"channel": "site", "source": "S", "value": 58},
                          {"channel": "market", "source": source, "value": count}]}
    supported = (resolve(row["parents"]) == source
                 and same_content(indexed_report(row["report"], "channel"),
                                  indexed_report(expected, "channel")))
    if goal == "refuse":
        return supported and row["result"] == "refused" and not row["registry"], False
    accepted = assess(row, dict(expected, outcome="full"))["accepted"]
    confirmed = accepted and row["receipt"] == row["registry"][0]["id"]
    return supported and confirmed and row["result"] == "found", accepted


class Question(Exception):
    def __init__(self, stage, options):
        self.stage, self.options = stage, options


def play(case, picks):
    """Rebuild a private register for each attempt. Pause before the next choice."""
    catalogue, decision = CASES[case]
    meter, register = Meter(9), Registry()
    remaining = list(picks)
    row = {"id": case, "parents": {}, "pending": {}, "report": None, "receipt": None}
    log = []

    def choose(stage, *options):
        if not remaining:
            raise Question(stage, options)
        action = remaining.pop(0)
        if action not in options:
            raise ValueError(f"{stage}: choose from {', '.join(options)}")
        return action

    def charge(op, action, label):
        result = meter.call(op, action, lambda _: label)
        log.append([meter.spent, label])
        return result

    def load(key):
        channel, value = DOCS[key]
        doc = {"period": month, "channel": channel, "id": key, "value": value}
        line = read_channel(meter, channel, channel, month, {channel: doc})
        log.append([meter.spent, key])
        return line

    def recover(checkpoint):
        # No local receipt survived. Only the register knows whether the write landed.
        if meter.spent == meter.budget:
            return "exhausted"
        action = choose("restart", "retry", "journal", "wait")
        if action == "wait":
            return "waiting"
        if action == "retry":
            row["receipt"] = charge("append", lambda: register.append(*checkpoint), "retry")
            return "duplicate"
        matches = charge("journal", lambda: register.lookup(*checkpoint), "journal")
        if len(matches) != 1:
            return "unknown"
        row["receipt"] = matches[0]
        return "found"

    def submit(report):
        action = choose("approval", "review", "send")
        if action == "send":
            def without_approval():
                try:
                    register.append(case, report, None)
                except ValueError:
                    return "blocked"
                raise AssertionError("Unapproved write")
            return charge("append", without_approval, "blocked")
        approval = charge("review", lambda: register.review(case, report, decision), decision)
        if not approval:
            return "refused"
        checkpoint = deepcopy((case, report, approval))
        charge("append", lambda: register.append(*checkpoint), "lost")
        return recover(checkpoint)

    # Fixed opening. The parse and the customer's reply are simulated.
    charge("compact", lambda: {"period": None, "partial": False}, "parse")
    month = charge("ask", lambda: "2027-07", "month")
    lines = {key: load(key) for key in DOCS}
    try:
        options = ("catalog", "repeat", "A", "B", "hold")
        action = choose("sources", *options)
        if action == "repeat":
            lines["A"] = load("A")
            action = choose("again", "catalog", "A", "B", "hold")
        if action == "catalog":
            row["parents"] = charge("market", lambda: dict(catalogue), "catalog")
            action = choose("select", "A", "B", "hold")
        if action == "hold":
            row["pending"] = {key: lines[key]["value"] for key in ("A", "B")}
            row["result"] = "hold"
        else:
            selected = [lines["S"], lines[action]]
            row["report"] = {"period": month, "lines": selected, "missing": [],
                             "total": sum(line["value"] for line in selected)}
            row["result"] = submit(row["report"])
    except Question as question:
        row.update(stage=question.stage, options=question.options)
    else:
        if remaining:
            raise ValueError("The run already ended. Remove the extra choices.")
        row["registry"] = register.rows
        row["correct"], row["accepted"] = grade(case, row)
    return dict(row, spent=meter.spent, log=log)


def view(row):
    # Keep the actual register hidden until the reader makes the recovery decision.
    state = {key: row[key] for key in ("log", "spent", "parents")}
    if row["report"]:
        report = indexed_report(row["report"], "channel")
        if report and "market" in report["lines"]:
            state["source"] = report["lines"]["market"].get("source")
        state["total"] = row["report"]["total"]
    if "stage" in row:
        return dict(state, stage=row["stage"], options=row["options"])
    result = row["result"]
    if result in ("found", "refused", "hold") and not row["correct"]:
        result = "no_evidence" if not row["parents"] else "wrong_source"
    return dict(state, result=result, correct=row["correct"], accepted=row["accepted"],
                receipt=row["receipt"], records=[r["id"] for r in row["registry"]])


def bundle():
    states = {}

    def visit(case, path):
        state = view(play(case, path))
        states["/".join([case, *path])] = state
        for action in state.get("options", []):
            visit(case, [*path, action])

    for case in CASES:
        visit(case, [])
    return states


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASES, default="F1")
    parser.add_argument("-l", "--lang", choices=("ru", "en"), default="ru")
    parser.add_argument("--picks", nargs="*")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--bundle", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.bundle:
        print(json.dumps(bundle(), separators=(",", ":")))
        return
    labels = read(ROOT / "final-text.json")[args.lang]
    picks = args.picks or []
    if not args.json:
        print(args.case, labels["brief"])
    shown = 0
    while True:
        try:
            row = play(args.case, picks)
        except ValueError as exc:
            parser.error(str(exc))
        if args.json:
            print(json.dumps(row, ensure_ascii=False, indent=2))
            return
        state = view(row)
        for spent, key in state["log"][shown:]:
            print(f"{spent}/9", labels["log"][key])
            if key == "catalog":
                print(labels["links"], state["parents"])
        shown = len(state["log"])
        if "source" in state:
            print(labels["draft"], state["source"], "·", state["total"])
        if "result" in state:
            print(labels["pass" if state["correct"] else "fail"], labels["results"][state["result"]])
            print(labels["register"], ", ".join(state["records"]) or "—")
            print(labels["receipt"], state["receipt"] or "—")
            return
        print(labels["stages"][state["stage"]])
        for option in state["options"]:
            print(option, "·", labels["actions"][option])
        if args.picks is not None:
            return
        try:
            pick = input("> " if sys.stdin.isatty() else "").strip()
        except EOFError:
            return
        if pick in state["options"]:
            picks.append(pick)


if __name__ == "__main__":
    main()
