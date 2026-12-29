"""Compare three ways to resolve two current pilot deadlines. Python 3.12."""

import argparse
import json

from experiment import DEFAULT_DATA, Library

POLICIES = ("first", "priority", "stop")


def choose(limits, policy, winner):
    if len(set(limits.values())) == 1:
        return next(iter(limits)), "agree"
    if policy == "first":
        return next(iter(limits)), "first_hit"
    if policy == "priority" and winner in limits:
        return winner, "precedence"
    return None, "conflict"


def execute(library, hits, channel, day, register, policy, budget=2):
    if policy not in POLICIES or any(type(n) is not int or n < 0 for n in (day, budget)):
        raise ValueError("Check policy, day and read budget")
    if len(hits) != 2 or set(hits) != set(register["pair"]):
        raise ValueError("Expected the two sources covered by this register")

    # Preserve search order. This register requires both passages before any verdict.
    limits = {}
    for key in hits[:budget]:
        doc = library.read(key)
        limits[key] = doc["facts"]["days"] if doc is not None else None
    if budget < len(hits):
        return {"reads": limits, "pending": hits[budget:], "reason": "budget",
                "consensus": None, "decision": None}
    if None in limits.values():
        return {"reads": limits, "reason": "unavailable", "decision": None}

    checked = policy == "priority" and len(set(limits.values())) > 1
    winner = register["by_channel"].get(channel) if checked else None
    source, reason = choose(limits, policy, winner)
    # Diagnostic only: can we answer the narrower question under both rules?
    answers = {day <= limit for limit in limits.values()}
    result = {
        "reads": limits,
        "reason": reason,
        "consensus": next(iter(answers)) if len(answers) == 1 else None,
        "decision": None,
    }
    if checked:
        result["priority_ref"] = "sources.html#precedence"
    if source is not None:
        limit = limits[source]
        result["decision"] = {"source": source, "limit": limit, "allowed": day <= limit}
    return result


def compare(data, case_id=None, reverse=False, day=8, budget=2):
    task = data["conflict"]
    library = Library([*data["docs"], task["instruction"]], [])
    hits = task["hits"][::-1] if reverse else task["hits"]
    rows = []
    for case in task["cases"]:
        if case_id is not None and case["id"] != case_id:
            continue
        row = dict(case)
        for policy in POLICIES:
            row[policy] = execute(library, hits, case["channel"], day, task["register"], policy, budget)
        rows.append(row)
    if not rows:
        raise ValueError(f"Unknown case: {case_id}")
    return {"day": day, "hits": hits, "results": rows}


def main():
    data = json.loads(DEFAULT_DATA.read_text(encoding="utf-8"))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=[c["id"] for c in data["conflict"]["cases"]])
    parser.add_argument("--reverse", action="store_true", help="reverse only the search order")
    parser.add_argument("--day", type=int, default=8, help="calendar days since closing")
    parser.add_argument("--budget", type=int, default=2, help="reads per policy for the two clauses")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    if args.day < 0:
        parser.error("--day must be nonnegative")
    if args.budget < 0:
        parser.error("--budget must be nonnegative")
    report = compare(data, args.case, args.reverse, args.day, args.budget)
    if args.json:
        print(json.dumps(report, indent=2))
        return
    print(f"day={args.day} hits={', '.join(report['hits'])}")
    for row in report["results"]:
        print(f"{row['id']}  channel={row['channel']}")
        for policy in POLICIES:
            run = row[policy]
            decision = run["decision"]
            answer = "pause" if decision is None else (
                f"allowed={decision['allowed']} limit={decision['limit']} "
                f"source={decision['source']}"
            )
            pending = ", ".join(run.get("pending", []))
            suffix = f" pending={pending}" if pending else ""
            print(f"  {policy}: {answer} ({run['reason']}){suffix}")


if __name__ == "__main__":
    main()
