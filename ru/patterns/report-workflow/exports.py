"""Two corrections to one channel. Run offline with python3 exports.py."""

import argparse
import json

from experiment import Meter, indexed_report, read_channel, same_content
from history import registered_t1
from revision import channel_lines
from writers import Register, replace_line


# Each case is a separate snapshot of the marketplace's May export catalogue.
# Each pair gives the delivery count and the ID of the export it supersedes.
CASES = {
    "chain": {"A": (29, "M0"), "B": (27, "A")},
    "fork":  {"A": (29, "M0"), "B": (27, "M0")},
    "equal": {"A": (29, "M0"), "B": (29, "M0")},
    "cycle": {"A": (29, "B"),  "B": (27, "A")},
}
# Independent acceptance criteria. None requires a documented stop before review.
GOALS = {"chain": ("B", 27, 91), "fork": None, "equal": None, "cycle": None}


def resolve(parent):
    if set(parent) != {"A", "B"}:
        return None
    for newer, older in (("A", "B"), ("B", "A")):
        if (parent[newer] == older
                and parent[older] == "M0"):
            return newer
    return None


def evaluate(row, original, case):
    goal = GOALS[case]
    rows = row["registry"]
    if not rows or not same_content(rows[0], original):
        return False
    if goal is None:
        evidence = {
            key: {"line": {"channel": "market", "source": key, "value": value}, "supersedes": parent}
            for key, (value, parent) in CASES[case].items()
        }
        return (row["choice"] is None and len(rows) == 1
                and same_content(row["unresolved"], evidence)
                and [e["op"] for e in row["trace"]] == ["market", "market", "stop"])
    source, count, total = goal
    expected = indexed_report(original["report"], "channel")
    if (len(rows) != 2 or row["unresolved"] or expected is None
            or set(expected["lines"]) != {"site", "market"}):
        return False
    expected["lines"]["market"] = {"channel": "market", "source": source, "value": count}
    expected["total"] = total
    entry = rows[1]
    approval = entry["approval"]
    return (entry["id"] == "R2" and entry["replaces"] == approval["base"] == original["id"]
            and entry["request"] == approval["request"] == original["request"]
            and row["choice"] == source and approval["id"] == "OK-" + source
            and same_content(indexed_report(entry["report"], "channel"), expected)
            and same_content(approval["report"], entry["report"]))


def execute(original, spent, catalogue, order, mode):
    store = Register(original, guarded=True)
    meter = Meter(10)
    meter.spent = spent
    lines, parent = {}, {}
    for key in order:
        value, previous = catalogue[key]
        doc = {"id": key, "period": "2027-05", "channel": "market", "value": value}
        line = read_channel(meter, "market", "market", original["report"]["period"], {"market": doc})
        if line is None:
            raise ValueError("Wrong period, channel or value")
        lines[key], parent[key] = line, previous

    choice = order[-1] if mode == "last" else resolve(parent)
    unresolved = {}
    if choice is None:
        unresolved = {key: {"line": lines[key], "supersedes": parent[key]} for key in order}
        meter.note("stop", "unresolved")
    else:
        report = replace_line(original, original, lines[choice])
        approval = meter.call("review", lambda: store.approve("OK-" + choice, original["id"], report), str)
        meter.call("append", lambda: store.append(approval), str)
    return {"mode": mode, "choice": choice, "unresolved": unresolved, "parents": parent,
            "lines": lines, "spent": meter.spent, "trace": meter.trace, "registry": store.rows}


def compare(case="chain", order="BA"):
    if case not in CASES or order not in ("AB", "BA"):
        raise ValueError("Choose a case and an arrival order")
    original, spent = registered_t1()
    runs = []
    for mode in ("last", "linked"):
        row = execute(original, spent, CASES[case], order, mode)
        row["correct"] = evaluate(row, original, case)
        runs.append(row)
    return runs


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASES, default="chain")
    parser.add_argument("--order", choices=("AB", "BA"), default="BA")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--bundle", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.bundle:
        print(json.dumps({f"{case}/{order}": compare(case, order)
                          for case in CASES for order in ("AB", "BA")}))
    else:
        runs = compare(args.case, args.order)
        if args.json:
            print(json.dumps(runs, indent=2, ensure_ascii=False))
        else:
            for key in args.order:
                print(key, runs[0]["lines"][key]["value"], "supersedes", runs[0]["parents"][key])
            for row in runs:
                entry = row["registry"][-1]
                print(row["mode"], "·", row["spent"], "/ 10 · correct", row["correct"])
                if row["unresolved"]:
                    print("  stop · unresolved", *sorted(row["unresolved"]))
                print(" ", entry["id"], entry["approval"]["id"], "·", entry["report"]["total"],
                      "·", channel_lines(entry["report"])["market"]["source"])
