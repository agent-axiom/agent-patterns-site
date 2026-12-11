"""After a stale archive, retry the marketplace or return a partial report."""

import argparse
import json

from experiment import ROOT, Sources, run

BUDGET = 4
CASES = ("P4", "P5")


def compare(data, cases):
    results = []
    for case in cases:
        row = {"id": case["id"]}
        for policy in ("retry", "partial"):
            # Replay the same responses from the start for each policy.
            sources = Sources(case, data["payloads"])
            row[policy] = run(
                "revised", data["period"], BUDGET, sources.read,
                stop_on_stale=(policy == "partial"),
            )
        results.append(row)
    return {"period": data["period"], "budget": BUDGET, "results": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASES, help="run only one scenario")
    parser.add_argument("--json", action="store_true", help="include full traces as JSON")
    args = parser.parse_args()
    data = json.loads((ROOT / "scenarios.json").read_text(encoding="utf-8"))
    by_id = {case["id"]: case for case in data["cases"]}
    selected = (args.case,) if args.case else CASES
    result = compare(data, [by_id[key] for key in selected])
    if args.json:
        print(json.dumps(result, indent=2))
        return
    print(f"Period: {result['period']}. Read limit per policy: {BUDGET}.")
    for row in result["results"]:
        for policy in ("retry", "partial"):
            path = row[policy]
            report = path["report"]
            total = report["total"] if report["total"] is not None else "unknown"
            print(
                f"{row['id']} {policy}: reads={path['calls']}, {report['status']}, "
                f"subtotal={report['subtotal']}, total={total}, stop={path['stop']}"
            )


if __name__ == "__main__":
    main()
