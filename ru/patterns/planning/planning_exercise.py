"""Choose what to do with a marketplace read already in flight."""

import argparse
import json

from deadline import common_prefix
from experiment import ROOT, assemble, check_response
from sent_read import NOTICE

NOW = NOTICE["at"]
EXPORT_AT = NOW + 2
ACTIONS = ("wait", "export", "partial")
# The next possible response time is known; its contents are not.
CASES = {
    "P14": {"budget": 4, "deadline": 6, "market_at": 5},
    "P15": {"budget": 5, "deadline": 6, "market_at": 5},
    "P16": {"budget": 5, "deadline": 5, "market_at": 6},
}


def blocked(action, case, calls):
    if action == "export" and calls >= case["budget"]:
        return "read_budget"
    if action == "export" and EXPORT_AT > case["deadline"]:
        return "deadline"
    if action == "wait" and case["market_at"] > case["deadline"]:
        return "deadline"
    return None


def replay(key, source, data):
    if source == "market" and key == "P15":
        return {"error": "maintenance"}
    return data["payloads"]["market_jun"]


def finish(key, action, prefix, data):
    case = CASES[key]
    responses = prefix["calls"]
    calls = responses + 1
    retry_at = prefix["trace"][1]["response"]["retry_after_minutes"]
    trace = [
        {"event": "dispatch", "at": retry_at, "source": "market", "calls": calls},
        NOTICE,
    ]
    reason = blocked(action, case, calls)
    if reason:
        trace.append({"event": "denied", "at": NOW, "action": action, "reason": reason})
        return {
            "admissible": False, "calls": calls, "responses": responses, "elapsed": NOW,
            "reason": reason, "report": None, "trace": trace,
        }

    accepted = prefix["report"]["accepted"].copy()
    elapsed = NOW
    reason = "partial_by_choice"
    pending = []
    if action != "partial":
        pending.append((case["market_at"], "market"))
    if action == "export":
        calls += 1
        trace.append({"event": "dispatch", "at": NOW, "source": "export", "calls": calls})
        pending.append((EXPORT_AT, "export"))

    # Only responses observed before we stop can contribute to the report.
    for at, source in sorted(pending):
        if at > case["deadline"]:
            break
        elapsed = at
        response = replay(key, source, data)
        responses += 1
        _, reason = check_response(response, "market", data["period"])
        trace.append({
            "event": "response", "at": at, "source": source,
            "response": response, "reason": reason,
        })
        if reason == "accepted":
            accepted["market"] = {"source": source, "delivered": response["delivered"]}
            break
    return {
        "admissible": True, "calls": calls, "responses": responses, "elapsed": elapsed,
        "reason": reason, "report": assemble(accepted), "trace": trace,
    }


def compare(data, cases, actions):
    prefix = common_prefix(data)
    if prefix["stop"] != "partial_by_choice" or prefix["calls"] != 3:
        raise ValueError("Expected the original P4 setup with three completed reads")
    # The read limits differ by case, so omit the old fixed limit's balance.
    for event in prefix["trace"]:
        del event["remaining"]
    results = []
    for key in cases:
        row = {"id": key, **CASES[key]}
        for action in actions:
            row[action] = finish(key, action, prefix, data)
        results.append(row)
    return {
        "period": data["period"], "now": NOW, "export_at": EXPORT_AT,
        "prefix": prefix["trace"], "results": results,
    }


def print_brief(result):
    shop, _, archive = result["prefix"]
    print(f"Period: {result['period']}. Website: {shop['response']['delivered']}.")
    print(f"Archive: {archive['response']['delivered']} ({archive['response']['period']}).")
    print(f"t={NOW}: 4 reads sent, 3 replies. Marketplace retry sent at t=3.")
    print(f"Recovery estimate: t={NOTICE['retry_at']}. Export started now returns at t={EXPORT_AT}.")
    for row in result["results"]:
        print(
            f"{row['id']}: read limit={row['budget']}, deadline t={row['deadline']}, "
            f"marketplace reply at t={row['market_at']}"
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASES)
    parser.add_argument("--action", choices=ACTIONS)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--brief", action="store_true", help="show only the decision inputs")
    mode.add_argument("--json", action="store_true", help="include full traces")
    args = parser.parse_args()
    data = json.loads((ROOT / "scenarios.json").read_text(encoding="utf-8"))
    actions = [args.action] if args.action else ACTIONS
    result = compare(data, [args.case] if args.case else CASES, [] if args.brief else actions)
    if args.brief:
        print_brief(result)
    elif args.json:
        print(json.dumps(result, indent=2))
    else:
        for row in result["results"]:
            for action in actions:
                path = row[action]
                report = path["report"]
                outcome = "blocked, no report"
                if report:
                    total = report["total"] if report["total"] is not None else "unknown"
                    outcome = f"{report['status']}, subtotal={report['subtotal']}, total={total}"
                print(
                    f"{row['id']} {action}: t={path['elapsed']}, reads={path['calls']}, "
                    f"replies={path['responses']}, {outcome}, reason={path['reason']}"
                )


if __name__ == "__main__":
    main()
