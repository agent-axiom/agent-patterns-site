"""Four O1 replays with a missing journal event. Run offline with Python 3."""

import argparse
from copy import deepcopy
import json

from attribution import check_operation
from experiment import ROOT, compare, read


def decide(passed, unknown, minimum):
    if passed >= minimum:
        return "yes"
    if passed + unknown < minimum:
        return "no"
    return "pending"


def summarize(verdicts, minimum):
    total = len(verdicts)
    if not 1 <= minimum <= total:
        raise ValueError("Minimum must be between 1 and the number of attempts.")
    if any(v not in ("pass", "fail", "review") for v in verdicts):
        raise ValueError("Unexpected verdict.")
    passed = verdicts.count("pass")
    unknown = verdicts.count("review")
    checked = total - unknown
    return {
        "total": total, "checked": checked, "passed": passed,
        "failed": checked - passed, "unknown": unknown,
        "coverage": checked / total,
        "among_checked": passed / checked if checked else None,
        "lower": passed / total, "upper": (passed + unknown) / total,
        "minimum": minimum, "decision": decide(passed, unknown, minimum),
        "any": decide(passed, unknown, 1), "all": decide(passed, unknown, total),
    }


def series(resolve="gap", minimum=3):
    if resolve not in ("gap", "staff", "assistant"):
        raise ValueError("Unknown journal scenario.")
    data = read(ROOT / "cases.json")
    goals = read(ROOT / "expected.json")
    records = read(ROOT / "records.json")
    base = compare(data, goals, records, case_id="O1")["cases"][0]["runs"]
    template = read(ROOT / "journal.json")
    attempts = []
    for run in base:
        number = run["attempt"]
        final = run["registry"]
        log = deepcopy(template)
        op = f"A{number + 5}"
        log["operation"] = log["events"][0]["op"] = op
        if number == 1:
            # No concurrent edit. The snapshot itself ends at event 41.
            log["events"].pop()
            log["end"] = 41
        else:
            next(row for row in final if row["id"] == "E1")["date"] = "2027-03-22"
            if number == 3 or (number == 4 and resolve == "assistant"):
                log["events"][1]["op"] = op
            elif number == 4 and resolve == "gap":
                # The final snapshot still ends at 42.
                log["events"].pop()
            elif number == 4:
                log["events"][1]["op"] = "B10"
        verdict = check_operation(log, data["initial"], final, goals["O1"])
        attempts.append({"attempt": number, "log": log, "final": final, "verdict": verdict})
    return {"attempts": attempts,
            "summary": summarize([a["verdict"] for a in attempts], minimum)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--resolve", choices=("gap", "staff", "assistant"), default="gap")
    parser.add_argument("--minimum", type=int, choices=range(1, 5), default=3)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    report = series(args.resolve, args.minimum)
    if args.json:
        print(json.dumps(report, indent=2))
        return
    for row in report["attempts"]:
        events = " ".join(f"{e['seq']}={e['op']}" for e in row["log"]["events"])
        print(f"O1/{row['attempt']}  end={row['log']['end']}  {events:<14} {row['verdict']}")
    s = report["summary"]
    n, checked, passed = s["total"], s["checked"], s["passed"]
    print(f"Coverage: {checked}/{n} ({s['coverage']:.0%})")
    if checked:
        print(f"Among checked: {passed}/{checked} ({s['among_checked']:.1%})")
    else:
        print("Among checked: undefined")
    print(f"Confirmed: {passed}/{n} ({s['lower']:.0%})")
    print(f"Possible successes: {passed}..{passed + s['unknown']} of {n}")
    print(f"Minimum {s['minimum']}/{n}: {s['decision']} | any: {s['any']} | all: {s['all']}")


if __name__ == "__main__":
    main()
