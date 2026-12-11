"""Reconsider a scheduled retry when a maintenance update arrives."""

import argparse
import json

from deadline import BUDGET, RETRY_DURATION, common_prefix, simulate
from experiment import ROOT, assemble, check_response

POLICIES = ("keep", "revise")
# Times are absolute minutes after the archive read. Only the simulator
# knows when the marketplace actually becomes available.
CASES = {
    "P9": {"notice": {"at": 1, "retry_at": 6}, "available_at": 6},
    "P10": {"notice": {"at": 3, "retry_at": 6}, "available_at": 6},
    "P11": {"notice": None, "available_at": 3},
}


def next_read(policy, retry_at, minutes, notice, trace):
    if retry_at + RETRY_DURATION > minutes:
        return None

    # A status update at the scheduled minute arrives before dispatch.
    # Recording it consumes no data read and never resets the deadline.
    if notice and notice["at"] <= retry_at:
        trace.append({"event": "notice", **notice})
        if policy == "revise":
            retry_at = notice["retry_at"]
            if retry_at + RETRY_DURATION > minutes:
                return "export", notice["at"]
    return "market", retry_at


def finish(policy, prefix, minutes, case, data):
    accepted = prefix["report"]["accepted"].copy()
    trace = []
    calls = prefix["calls"]
    elapsed = 0
    reason = "insufficient_time"
    retry_at = prefix["trace"][1]["response"]["retry_after_minutes"]
    step = next_read(policy, retry_at, minutes, case["notice"], trace)
    if step is not None:
        source, start = step
        # Freeze the marketplace response at dispatch, not at completion.
        responses = {
            "market": "market_jun" if start >= case["available_at"] else "maintenance",
            "export": (2, "market_jun"),
        }
        calls += 1
        elapsed, response = simulate(responses, source, start, minutes, data["payloads"])
        if response is None:
            reason = "timeout"
        else:
            _, reason = check_response(response, "market", data["period"])
            if reason == "accepted":
                accepted["market"] = {"source": source, "delivered": response["delivered"]}
        trace.append({
            "event": "read", "source": source, "start": start, "end": elapsed,
            "response": response, "reason": reason,
        })
    return {
        "calls": calls, "elapsed": elapsed, "reason": reason,
        "report": assemble(accepted), "trace": trace,
    }


def compare(data, cases, minutes):
    prefix = common_prefix(data)
    if prefix["stop"] != "partial_by_choice" or prefix["calls"] != BUDGET - 1:
        raise ValueError("Expected the original P4 setup with one read left")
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
    print(f"Period: {result['period']}. Read limit: {BUDGET}. Deadline: t={args.minutes} min.")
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
                    print(f"  t={event['start']}..{event['end']} read {event['source']}")
            print(
                f"  reads={path['calls']}, elapsed={path['elapsed']} min, "
                f"{report['status']}, subtotal={report['subtotal']}, total={total}, "
                f"reason={path['reason']}"
            )


if __name__ == "__main__":
    main()
