"""Count a read at dispatch, even if another source answers first."""

import argparse
import json

from deadline import common_prefix
from experiment import ROOT, assemble, check_response

DEADLINE = 6
READ_DURATION = 2
NOTICE = {"event": "notice", "at": 4, "retry_at": 8}
POLICIES = ("unchecked", "checked")
CASES = {
    "P12": {"market": "maintenance", "export": "market_jun"},
    "P13": {"market": "market_jun", "export": "market_jun"},
}


def finish(policy, prefix, budget, case, data):
    accepted = prefix["report"]["accepted"].copy()
    calls = prefix["calls"]
    trace = []
    pending = []

    def dispatch(source, at):
        nonlocal calls
        if policy == "checked" and calls >= budget:
            trace.append({
                "event": "denied", "at": at, "source": source, "reason": "read_budget",
            })
            return
        calls += 1
        trace.append({"event": "dispatch", "at": at, "source": source, "calls": calls})
        pending.append((at + READ_DURATION, source))

    retry_at = prefix["trace"][1]["response"]["retry_after_minutes"]
    dispatch("market", retry_at)
    trace.append(NOTICE)
    if NOTICE["at"] + READ_DURATION <= DEADLINE < NOTICE["retry_at"] + READ_DURATION:
        dispatch("export", NOTICE["at"])

    # Both reads take two minutes, so replies arrive in dispatch order.
    for elapsed, source in pending:
        token = case[source]
        response = {"error": token} if token == "maintenance" else data["payloads"][token]
        _, reason = check_response(response, "market", data["period"])
        trace.append({
            "event": "response", "at": elapsed, "source": source,
            "response": response, "reason": reason,
        })
        if reason == "accepted":
            accepted["market"] = {"source": source, "delivered": response["delivered"]}
            # Stop listening. An outstanding request still counts.
            break
    return {
        "calls": calls, "over_budget": calls > budget,
        "elapsed": elapsed, "reason": reason,
        "report": assemble(accepted), "trace": trace,
    }


def compare(data, cases, budget):
    if budget not in (4, 5):
        raise ValueError("This example requires a read limit of 4 or 5")
    prefix = common_prefix(data)
    if prefix["stop"] != "partial_by_choice" or prefix["calls"] != 3:
        raise ValueError("Expected the original P4 setup with three completed reads")
    # The same three reads now count against the selected limit.
    for number, event in enumerate(prefix["trace"], start=1):
        event["remaining"] = budget - number
    results = []
    for key in cases:
        row = {"id": key}
        for policy in POLICIES:
            row[policy] = finish(policy, prefix, budget, CASES[key], data)
        results.append(row)
    return {
        "period": data["period"], "budget": budget, "minutes": DEADLINE,
        "prefix": prefix["trace"], "results": results,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASES, help="run only one scenario")
    parser.add_argument("--budget", type=int, choices=(4, 5), default=4, help="total read limit")
    parser.add_argument("--json", action="store_true", help="include the full traces as JSON")
    args = parser.parse_args()
    data = json.loads((ROOT / "scenarios.json").read_text(encoding="utf-8"))
    result = compare(data, [args.case] if args.case else CASES, args.budget)
    print_result(result, args.json)


def print_result(result, as_json):
    if as_json:
        print(json.dumps(result, indent=2))
        return
    print(f"Period: {result['period']}. Read limit: {result['budget']}. Deadline: t={DEADLINE} min.")
    for row in result["results"]:
        for policy in POLICIES:
            path = row[policy]
            report = path["report"]
            total = report["total"] if report["total"] is not None else "unknown"
            print(f"{row['id']} {policy}:")
            for event in path["trace"]:
                if event["event"] == "notice":
                    print(f"  t={event['at']} notice: retry at t={event['retry_at']}")
                else:
                    detail = event.get("reason", "")
                    print(f"  t={event['at']} {event['event']} {event['source']} {detail}".rstrip())
            print(
                f"  reads={path['calls']}, over_budget={path['over_budget']}, "
                f"elapsed={path['elapsed']} min, {report['status']}, "
                f"subtotal={report['subtotal']}, total={total}"
            )


if __name__ == "__main__":
    main()
