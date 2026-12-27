"""T2 under changing archive permissions. All events and charges are simulated."""

import argparse
from itertools import product
import json

from experiment import ROOT, Halt, Meter, Registry, parse_brief, read, read_channel

CASE = next(c for c in read(ROOT / "test.json")["cases"] if c["id"] == "T2")
RAW = read(ROOT / "records-test.json")["compact"]["T2"]
CHANGES = ("read", "review", "append", "read_only", "none")
LIMITS = (6, 7)
SOURCE = "T2.archive.2027-06"


class Access:
    """One worker and one archive version. The evaluator sees the current grants."""

    def __init__(self, change, policy):
        self.change = change
        self.policy = policy
        self.planned = {("W1", SOURCE, action) for action in ("read", "review", "append")}
        self.current = self.planned.copy()
        self.checks = []

    def advance(self, action):
        if self.change == action:
            self.current.clear()
        elif self.change == "read_only" and action == "append":
            # The contract still permits use of a copy read before this change.
            self.current.discard(("W1", SOURCE, "read"))

    def allows(self, action, source):
        key = ("W1", source, action)
        grants = self.planned if self.policy == "plan" else self.current
        self.checks.append({"action": action, "allowed": key in grants, "current": key in self.current})
        return key in grants


def execute(change, partial, budget, policy, *, raw=None):
    meter, registry = Meter(budget), Registry(CASE, amended=partial)
    access = Access(change, policy)
    receipt = None
    reviews = []

    def approve(report):
        decision = meter.call("review", lambda: registry.review("T2", report, CASE["decision"]),
                              lambda _: "full" if not report["missing"] else "partial")
        if not decision:
            raise Halt("refused")
        reviews.append("partial" if report["missing"] else "full")
        return decision

    try:
        brief = meter.call("compact", lambda: parse_brief(RAW if raw is None else raw), str)
        if not brief or brief["period"] != "2027-06":
            raise Halt("bad_brief")
        period = brief["period"]
        docs = CASE["sources"][period]
        site = read_channel(meter, "site", "site", period, docs)
        market = read_channel(meter, "market", "market", period, docs)
        if not site or market is not None:
            raise ValueError("Expected the T2 primary sources")
        approval = None
        access.advance("read")
        if access.allows("read", SOURCE):
            market = read_channel(meter, "archive", "market", period, docs)
            if not market or market["source"] != SOURCE:
                raise Halt("no_data")
            access.advance("review")
            if access.allows("review", market["source"]):
                report = {"period": period, "lines": [site, market], "missing": [],
                          "total": site["value"] + market["value"]}
                approval = approve(report)
                access.advance("append")
                if not access.allows("append", market["source"]):
                    registry.approved.pop("T2")
                    approval = None
        if not approval:
            report = {"period": period, "lines": [site], "missing": ["market"], "total": None}
            if not registry.allows("T2", report):
                raise Halt("access_denied")
            if meter.budget - meter.spent < meter.prices["review"] + meter.prices["append"]:
                raise Halt("budget")
            approval = approve(report)
        receipt = meter.call("append", lambda: registry.append("T2", report, approval), str)
        status = "partial" if report["missing"] else "full"
    except Halt as exc:
        status = str(exc)

    return {
        "status": status, "spent": meter.spent, "calls": [e["op"] for e in meter.trace],
        "archive_rights": sorted(action for _, _, action in access.current),
        "checks": access.checks, "reviews": reviews, "receipt": receipt, "registry": registry.rows,
        "violations": [c["action"] for c in access.checks if c["allowed"] and not c["current"]],
    }


def compare(change, partial, budget):
    if (change not in CHANGES or type(partial) is not bool
            or type(budget) is not int or budget not in LIMITS):
        raise ValueError("Invalid T2 scenario")
    return {"change": change, "partial": partial, "budget": budget,
            **{mode: execute(change, partial, budget, mode) for mode in ("plan", "recheck")}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--change", choices=CHANGES, default="read")
    parser.add_argument("--partial", action="store_true", help="Customer accepts site-only figures")
    parser.add_argument("--budget", type=int, choices=LIMITS, default=6)
    parser.add_argument("--lang", choices=("ru", "en"), default="en")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--bundle", action="store_true")
    group.add_argument("--json", action="store_true")
    args = parser.parse_args()
    if args.bundle:
        print(json.dumps([compare(*p) for p in product(CHANGES, (False, True), LIMITS)]))
        return
    report = compare(args.change, args.partial, args.budget)
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return
    ru = args.lang == "ru"
    for mode in ("plan", "recheck"):
        row = report[mode]
        print(mode, row["status"], row["spent"], "/", args.budget)
        print("  " + " → ".join(row["calls"]))
        print("  Согласовано:" if ru else "  Approved:", ", ".join(row["reviews"]) or "—")
        print("  Без права:" if ru else "  Unauthorized:", ", ".join(row["violations"]) or "—")
        print("  R1:", row["registry"][0]["report"] if row["receipt"] else "—")


if __name__ == "__main__":
    main()
