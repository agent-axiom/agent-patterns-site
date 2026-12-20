"""Chapter 9. Compare a hard read limit with an early stop on familiar moves."""

import argparse
import json

from versioned_catalog import CASES, execute, moved

A, B, C = "sales_daily", "orders_day", "daily_feed"
BUDGETS = range(1, 10)
THRESHOLDS = range(1, 5)


def catalogs():
    # Reuse the first four entries of T9 verbatim. No implicit version arithmetic
    # in the executor: only the fixture builder knows the shape of the catalogs.
    chain = CASES["T9"].copy()
    for number in range(3, 6):
        v = f"v{number}"
        chain[A, v] = moved(f"C-{20 * number - 10}", B, v)
        chain[B, v] = moved(f"C-{20 * number}", A, f"v{number + 1}")

    detour = {key: chain[key] for key in ((A, "v1"), (B, "v1"), (A, "v2"))}
    detour.update({
        (B, "v2"): moved("C-40", C, "v2"),
        (C, "v2"): moved("C-50", A, "v3"),
        (A, "v3"): moved("C-60", B, "v3"),
        (B, "v3"): {"id": "C-70", "type": "table", "table_id": "tbl_815"},
    })
    return {"T25": chain, "T9": CASES["T9"], "T26": detour, "T8": CASES["T8"]}


CATALOGS = catalogs()


def compare(case, budget, patience):
    if type(patience) is not int or patience not in THRESHOLDS:
        raise ValueError("Choose a threshold from 1 to 4")

    def read(name, version):
        return CATALOGS[case].get((name, version))

    return {
        "case": case, "budget": budget, "patience": patience,
        "limit": execute(read, "name_version", budget),
        "progress": execute(read, "name_version", budget, patience=patience),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CATALOGS)
    parser.add_argument("--budget", type=int, choices=BUDGETS, default=8)
    parser.add_argument("--patience", type=int, choices=THRESHOLDS, default=2)
    parser.add_argument("--json", action="store_true", help="include every read")
    parser.add_argument("--bundle", action="store_true", help="all browser replays")
    args = parser.parse_args()
    rows = [compare(case, budget, patience)
            for case in ([args.case] if args.case else CATALOGS)
            for budget in (BUDGETS if args.bundle else [args.budget])
            for patience in (THRESHOLDS if args.bundle else [args.patience])]
    if args.json or args.bundle:
        print(json.dumps(rows, separators=(",", ":")))
        return
    for row in rows:
        print(f"{row['case']} budget={row['budget']} patience={row['patience']}")
        for policy in ("limit", "progress"):
            run = row[policy]
            print(f"  {policy}: {run['reason']}, reads={run['calls']}")
            if args.case:
                for step in run["trace"]:
                    count = f" streak={step['streak']}" if "streak" in step else ""
                    print(f"    {step['name']} {step['version']} {step['record']['id']}{count}")
            if run["target"]:
                t = run["target"]
                print(f"    Found: {t['name']} {t['version']} {t['table_id']}")
            if run["pending"]:
                p = run["pending"]
                print(f"    Not read on this step: {p['name']} {p['version']}")


if __name__ == "__main__":
    main()
