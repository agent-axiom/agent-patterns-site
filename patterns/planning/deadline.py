"""Spend one last read under a deadline. Time is virtual, in whole minutes."""

import argparse
import json

from experiment import ROOT, Sources, assemble, check_response, run

BUDGET = 4
RETRY_DURATION = 1
POLICIES = ("wait", "alternative", "partial")
# Only the simulator knows the actual outcome and the export's duration.
CASES = {
    "P6": {"market": "market_jun", "export": (2, "market_may")},
    "P7": {"market": "maintenance", "export": (2, "market_jun")},
    "P8": {"market": "maintenance", "export": (5, "market_jun")},
}


def common_prefix(data):
    case = next(row for row in data["cases"] if row["id"] == "P4")
    sources = Sources(case, data["payloads"])

    def read(source):
        response = sources.read(source)
        if source == "market":
            # The maintenance notice gives an estimate relative to the decision.
            response = {**response, "retry_after_minutes": 3}
        return response

    return run("revised", data["period"], BUDGET, read, stop_on_stale=True)


def simulate(case, source, start, minutes, payloads):
    if source == "market":
        duration, token = RETRY_DURATION, case["market"]
    else:
        duration, token = case["export"]
    end = start + duration
    if end > minutes:
        return minutes, None
    if token == "maintenance":
        return end, {"error": "maintenance"}
    return end, payloads[token]


def finish(policy, prefix, minutes, case, data):
    accepted = prefix["report"]["accepted"].copy()
    retry_at = prefix["trace"][1]["response"]["retry_after_minutes"]
    trace = []
    elapsed = 0
    if "market" in accepted:
        reason = "market_confirmed"
    elif prefix["calls"] >= BUDGET:
        reason = "read_budget"
    elif policy == "partial":
        reason = "partial_by_choice"
    elif minutes == 0 or (policy == "wait" and retry_at + RETRY_DURATION > minutes):
        reason = "insufficient_time"
    else:
        source, start = ("market", retry_at) if policy == "wait" else ("export", 0)
        elapsed, response = simulate(case, source, start, minutes, data["payloads"])
        if response is None:
            reason = "timeout"
        else:
            # Both sources must supply a closed record for the marketplace.
            _, reason = check_response(response, "market", data["period"])
            if reason == "accepted":
                accepted["market"] = {"source": source, "delivered": response["delivered"]}
        trace.append({
            "source": source, "start": start, "end": elapsed,
            "response": response, "reason": reason,
        })
    return {
        "calls": prefix["calls"] + len(trace),
        "elapsed": elapsed,
        "reason": reason,
        "report": assemble(accepted),
        "trace": trace,
    }


def compare(data, cases, minutes):
    prefix = common_prefix(data)
    results = []
    for key in cases:
        row = {"id": key}
        for policy in POLICIES:
            row[policy] = finish(policy, prefix, minutes, CASES[key], data)
        results.append(row)
    return {
        "period": data["period"], "budget": BUDGET, "minutes": minutes,
        "prefix": prefix["trace"], "results": results,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASES, help="run only one scenario")
    parser.add_argument("--minutes", type=int, default=4, help="time left after the archive read")
    parser.add_argument("--json", action="store_true", help="include the traces as JSON")
    args = parser.parse_args()
    if args.minutes < 0:
        parser.error("--minutes must be nonnegative")
    data = json.loads((ROOT / "scenarios.json").read_text(encoding="utf-8"))
    result = compare(data, [args.case] if args.case else CASES, args.minutes)
    if args.json:
        print(json.dumps(result, indent=2))
        return
    print(f"Period: {result['period']}. Read limit: {BUDGET}. Minutes left: {args.minutes}.")
    for row in result["results"]:
        for policy in POLICIES:
            path = row[policy]
            report = path["report"]
            total = report["total"] if report["total"] is not None else "unknown"
            print(
                f"{row['id']} {policy}: reads={path['calls']}, elapsed={path['elapsed']} min, "
                f"{report['status']}, subtotal={report['subtotal']}, total={total}, "
                f"reason={path['reason']}"
            )


if __name__ == "__main__":
    main()
