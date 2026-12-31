"""Publish R2 at a cutoff or after all logs arrive. Times are virtual."""

import argparse
import json

from experiment import ROOT, assemble, evaluate


def snapshot(logs, arrivals, published_ms):
    seen = [source for source, at in arrivals.items() if at <= published_ms]
    missing = [source for source in arrivals if source not in seen]
    # Build a new report from the batches available at publication.
    pending = {}
    report = assemble([logs[source] for source in seen], pending=pending if missing else None)
    result = {
        "published_ms": published_ms,
        "reads": len(arrivals),
        "coverage": {"received": len(seen), "total": len(arrivals)},
        "seen": seen,
        "missing": missing,
        "report": report,
    }
    if pending:
        result["pending"] = pending
    return result


def compare(data, cutoff_ms):
    case = next(row for row in data["cases"] if row["id"] == "R2")
    # All reads start at t=0. Keep the operations log at 200 ms.
    delays = {source["id"]: source["delay_ms"] for source in data["sources"]}
    delays["ops"] = 200
    arrivals = dict(sorted(delays.items(), key=lambda item: item[1]))
    ready_ms = max(arrivals.values())
    early = snapshot(case["logs"], arrivals, min(cutoff_ms, ready_ms))
    complete = snapshot(case["logs"], arrivals, ready_ms)
    # The answer key is used only after both reports have been published.
    for result in (early, complete):
        result["score"] = evaluate(result["report"], case["expected"])
    return {
        "case": case["id"], "cutoff_ms": cutoff_ms, "start_ms": 0,
        "arrivals_ms": arrivals, "early": early, "all": complete,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cutoff-ms", type=int, default=120, help="early publication cutoff in ms")
    parser.add_argument("--api-ms", type=int, help="override the API log delay in ms")
    parser.add_argument("--json", action="store_true", help="include the full snapshots as JSON")
    args = parser.parse_args()
    if args.cutoff_ms < 0:
        parser.error("--cutoff-ms must be nonnegative")
    data = json.loads((ROOT / "data.json").read_text(encoding="utf-8"))
    if args.api_ms is not None:
        if args.api_ms < 0:
            parser.error("--api-ms must be nonnegative")
        api = next(s for s in data["sources"] if s["id"] == "api")
        api["delay_ms"] = args.api_ms
    result = compare(data, args.cutoff_ms)
    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return
    for policy in ("early", "all"):
        row = result[policy]
        coverage = row["coverage"]
        score = row["score"]
        print(
            f"{policy} at {row['published_ms']} ms: reads={row['reads']}, "
            f"logs={coverage['received']}/{coverage['total']}, "
            f"missing={', '.join(row['missing']) or '-'}, "
            f"correct={score['correct']}/{score['total']}"
        )
        for entry_id, target in row.get("pending", {}).items():
            print(f"  pending: {entry_id} -> {target}")
        for item in row["report"].values():
            print(f"  [{', '.join(item['evidence'])}] {item['text']}")


if __name__ == "__main__":
    main()
