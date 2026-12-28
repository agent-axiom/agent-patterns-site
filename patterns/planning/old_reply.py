"""Chapter 6. Replay a retry and a fallback export across a plan change."""

import argparse
import json

from deadline import common_prefix
from experiment import ROOT, assemble, check_response

CUTOFF = 6
POLICIES = ("fixed", "latest", "reconcile")
ORDERS = ("log-first", "export-first")
# Only the simulator sees the replies and their arrival times in advance.
# Each row holds the log reply, export reply and minute of the second reply.
CASES = {
    "P17": ("market_jun", "other_jun", 6),
    "P18": ("market_jun", "market_may", 6),
    "P19": ("maintenance", "market_jun", 6),
    "P20": ("market_jun", "market_jun", 6),
    "P21": ("market_jun", "other_jun", 7),
}


def schedule(case, order, payloads):
    log, export, second = CASES[case]
    responses = dict(payloads, maintenance={"error": "maintenance"},
                     other_jun={**payloads["market_jun"], "delivered": 34})
    times = (5, second) if order == "log-first" else (second, 5)
    return sorted([(times[0], "Q4", responses[log]),
                   (times[1], "Q5", responses[export])])


def decide(policy, valid):
    if not valid:
        return "partial", None, []
    if policy == "latest":
        key = next(reversed(valid))
        return "full", valid[key], [key]
    if len(set(valid.values())) > 1:
        return "review", None, sorted(valid)
    count = next(iter(valid.values()))
    return "full", count, sorted(valid)


def execute(prefix, period, budget, policy, replies):
    if policy not in POLICIES or budget not in (4, 5):
        raise ValueError("Unknown policy or read limit")
    calls = prefix["calls"]
    if calls != 3 or prefix["stop"] != "partial_by_choice":
        raise ValueError("Expected three completed reads from P4")
    pending = {}
    valid = {}
    trace = []
    publication = None

    def record(at, event, request=None, **details):
        trace.append({"at": at, "event": event, "request": request,
                      "calls": calls, "pending": sorted(pending),
                      "valid": valid.copy(), **details})

    def dispatch(at, key, source):
        nonlocal calls
        if calls >= budget:
            record(at, "denied", key)
            return
        calls += 1
        pending[key] = source
        record(at, "dispatch", key)

    def publish():
        status, count, ids = decide(policy, valid)
        accepted = prefix["report"]["accepted"].copy()
        if count is not None:
            accepted["market"] = {"source": "+".join(ids), "delivered": count}
        report = assemble(accepted)
        record(CUTOFF, "publish", status=status, total=report["total"])
        return {"decision": status, "basis": ids, "report": report}

    dispatch(3, "Q4", "log")
    retry_at = 8
    record(4, "notice", retry_at=retry_at)
    if policy != "fixed" and retry_at > CUTOFF:
        dispatch(4, "Q5", "export")

    # Replies to requests never sent are counterfactual and stay out of the trace.
    for at, key, response in replies:
        if key not in pending:
            continue
        if at > CUTOFF and publication is None:
            publication = publish()
        source = pending.pop(key)
        if publication is not None:
            record(at, "late", key, source=source, response=response)
            continue
        _, reason = check_response(response, "market", period)
        if reason == "accepted":
            valid[key] = response["delivered"]
        draft, count, _ = decide(policy, valid)
        record(at, "response", key, source=source, response=response,
               reason=reason, draft=draft, market=count)

    if publication is None:
        publication = publish()
    return {"policy": policy, "calls": calls, **publication, "trace": trace}


def compare(data, case, order, budget):
    if order not in ORDERS:
        raise ValueError("Unknown arrival order")
    prefix = common_prefix(data)
    replies = schedule(case, order, data["payloads"])
    return {"case": case, "order": order, "budget": budget,
            "period": data["period"], "shop": prefix["report"]["subtotal"],
            "cutoff": CUTOFF, "runs": [
                execute(prefix, data["period"], budget, policy, replies)
                for policy in POLICIES
            ]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASES)
    parser.add_argument("--order", choices=ORDERS)
    parser.add_argument("--budget", choices=(4, 5), type=int, default=5)
    parser.add_argument("--json", action="store_true", help="include event traces")
    parser.add_argument("--bundle", action="store_true", help="all browser scenarios")
    args = parser.parse_args()
    data = json.loads((ROOT / "scenarios.json").read_text(encoding="utf-8"))
    rows = [compare(data, case, order, budget)
            for case in ([args.case] if args.case else CASES)
            for order in ([args.order] if args.order else ORDERS)
            for budget in ((4, 5) if args.bundle else [args.budget])]
    if args.json or args.bundle:
        print(json.dumps(rows, indent=2))
        return
    for row in rows:
        print(row["case"], row["order"], "budget", row["budget"])
        for run in row["runs"]:
            total = run["report"]["total"]
            print(f"  {run['policy']}: reads={run['calls']} decision={run['decision']} "
                  f"report.status={run['report']['status']} "
                  f"total={total if total is not None else '-'} "
                  f"basis={','.join(run['basis']) or '-'}")


if __name__ == "__main__":
    main()
