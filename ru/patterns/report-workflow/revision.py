"""T1 after approval, before registration. Run offline with Python 3."""

import argparse
from copy import deepcopy
import json

from experiment import CHANNELS, ROOT, Halt, Meter, Registry, assess, indexed_report, parse_brief, read, read_channel


# A structured amendment names immutable source versions, not their contents.
CHANGES = {
    "market": ("2027-05", "T1.site.2027-05", "T1.market.2027-05.v2"),
    "same": ("2027-05", "T1.site.2027-05", "T1.market.2027-05.v3"),
    "month": ("2027-06", "T1.site.2027-06", "T1.market.2027-06"),
}
EXTRA = {
    "T1.market.2027-05.v2": {"period": "2027-05", "channel": "market", "value": 29},
    "T1.market.2027-05.v3": {"period": "2027-05", "channel": "market", "value": 31},
}
EXPECTED = {"market": (64, 29, 93), "same": (64, 31, 95), "month": (70, 33, 103)}


class RevisionMeter(Meter):
    def call(self, op, action, describe):
        try:
            return super().call(op, action, describe)
        except Halt as exc:
            if str(exc) == "budget":
                self.trace[-1]["blocked"] = op
            raise


def reusable(old_period, line, period, channel, source):
    return (old_period == period
            and line["channel"] == channel
            and line["source"] == source)


def channel_lines(report):
    """These corrections require one line per channel in the original report."""
    indexed = indexed_report(report, "channel")
    if indexed is None or set(indexed["lines"]) != set(CHANNELS):
        raise ValueError("Expected one line per channel")
    return indexed["lines"]


def prepare(meter, docs, period, versions, previous=None):
    lines = []
    prior = channel_lines(previous) if previous is not None else None
    for channel, source in zip(CHANNELS, versions):
        if prior:
            old = prior[channel]
            if reusable(previous["period"], old, period, channel, source):
                lines.append(deepcopy(old))
                meter.note("reuse", source)
                continue
        line = read_channel(meter, channel, channel, period, {channel: docs.get(source)})
        if line is None or line["source"] != source:
            raise Halt("no_data")
        lines.append(line)
    return {"period": period, "lines": lines, "missing": [],
            "total": sum(line["value"] for line in lines)}


def execute(case, raw, docs, change, budget, mode, decision):
    meter, register = RevisionMeter(budget), Registry()
    original = revised = receipt = None
    try:
        brief = meter.call("compact", lambda: parse_brief(raw), lambda b: str(b))
        if not brief or brief["period"] is not None:
            raise Halt("bad_brief")
        month = meter.call("ask", lambda: case["clarification"], str)
        versions = [case["sources"][month][c]["id"] for c in CHANNELS]
        original = prepare(meter, docs, month, versions)
        first = meter.call("review", lambda: register.review("T1", original, case["decision"]),
                           lambda _: "v1")
        if first is None:
            raise Halt("refused")
        meter.note("amend", change)
        # In this in-memory registry the amendment revokes v1 before any new read.
        register.approved.pop("T1")
        month, *versions = CHANGES[change]
        revised = prepare(meter, docs, month, versions, original if mode == "reuse" else None)
        approval = meter.call("review", lambda: register.review("T1", revised, decision),
                              lambda _: "v2 " + decision)
        if approval is None:
            raise Halt("refused")
        receipt = meter.call("append", lambda: register.append("T1", revised, approval), str)
        status = "registered"
    except Halt as exc:
        status = str(exc)
    return {"id": "T1", "mode": mode, "status": status, "spent": meter.spent,
            "trace": meter.trace, "original": original, "report": revised,
            "receipt": receipt, "registry": register.rows}


def compare(change="market", budget=8, decision="approve"):
    if change not in CHANGES or type(budget) is not int or not 5 <= budget <= 9:
        raise ValueError("Choose a known amendment and a budget of 5 to 9.")
    if decision not in ("approve", "refuse"):
        raise ValueError("Unknown reviewer decision.")
    case = next(c for c in read(ROOT / "test.json")["cases"] if c["id"] == "T1")
    raw = read(ROOT / "records-test.json")["compact"]["T1"]
    docs = {doc["id"]: doc for sources in case["sources"].values()
            for doc in sources.values() if doc}
    docs.update({key: {"id": key, **doc} for key, doc in EXTRA.items()})
    period, site, market = CHANGES[change]
    a, b, total = EXPECTED[change]
    goal = {"outcome": "full", "period": period, "missing": [], "total": total,
            "lines": [{"channel": "site", "source": site, "value": a},
                      {"channel": "market", "source": market, "value": b}]}
    rows = []
    for mode in ("restart", "reuse"):
        row = execute(case, raw, docs, change, budget, mode, decision)
        row["accepted"] = assess(row, goal)["accepted"]
        rows.append(row)
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--change", choices=CHANGES, default="market")
    parser.add_argument("--budget", type=int, choices=range(5, 10), default=8)
    parser.add_argument("--decision", choices=("approve", "refuse"), default="approve")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--bundle", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.bundle:
        print(json.dumps({f"{change}/{budget}/{decision}": compare(change, budget, decision)
                          for change in CHANGES for budget in range(5, 10)
                          for decision in ("approve", "refuse")}))
    else:
        rows = compare(args.change, args.budget, args.decision)
        if args.json:
            print(json.dumps(rows, indent=2, ensure_ascii=False))
        else:
            for row in rows:
                print(row["mode"], "·", row["status"], "·", row["spent"], "/", args.budget)
                for event in row["trace"]:
                    print(f"  {event['spent']} (+{event['cost']}) {event['op']} {event['detail']}")
                print("  R1:", row["registry"][0]["report"] if row["registry"] else "—")
