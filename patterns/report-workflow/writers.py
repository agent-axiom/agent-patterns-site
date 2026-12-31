"""Two simultaneous corrections to T1, replayed in a chosen commit order."""

import argparse
from copy import deepcopy
import json
from threading import Lock

from experiment import Meter, indexed_report, read_channel, same_content
from history import current, registered_t1
from revision import EXTRA, channel_lines


MARKET = "T1.market.2027-05.v2"
DOCS = {"market": dict(EXTRA[MARKET], id=MARKET),
        "site": {"id": "T1.site.2027-05.v2", "period": "2027-05", "channel": "site", "value": 66}}


class Register:
    """One request, one shared in-memory register. Only approved snapshots can be written."""

    def __init__(self, original, guarded):
        self.rows = [deepcopy(original)]
        self.guarded = guarded
        self.lock = Lock()
        self.approvals = {}

    def approve(self, key, base, report):
        with self.lock:
            if key in self.approvals:
                raise ValueError("Approval IDs are immutable")
            self.approvals[key] = dict(id=key, base=base, request=self.rows[0]["request"],
                                       reviewer=self.rows[0]["approval"]["reviewer"],
                                       supervisor="S2", report=deepcopy(report))
            return key

    def append(self, key):
        with self.lock:
            approval = self.approvals[key]
            base = approval["base"]
            if self.guarded and current(self.rows)["id"] != base:
                return "conflict"
            receipt = f"R{len(self.rows) + 1}"
            self.rows.append(dict(id=receipt, replaces=base, request=approval["request"],
                                  report=deepcopy(approval["report"]), approval=deepcopy(approval)))
            return receipt

    def latest(self):
        with self.lock:
            return deepcopy(current(self.rows))


def replace_line(base, original, line):
    """Only combine corrections to different channels of the same monthly report."""
    report = deepcopy(base["report"])
    if report["period"] != original["report"]["period"]:
        raise ValueError("Different period")
    channel = line["channel"]
    previous = channel_lines(original["report"])[channel]
    target = channel_lines(report)[channel]
    if not same_content(previous, target):
        raise ValueError("The same channel changed. Resolve the conflict first.")
    target.update(line)
    report["total"] = sum(r["value"] for r in report["lines"])
    return report


def execute(original, spent, mode, first, after):
    store = Register(original, guarded=mode == "guarded")
    meter = Meter(15)
    meter.spent = spent
    keys = {"market": "AM", "site": "AS"}
    patches = {}

    def review(key, base, report, accept=True):
        return meter.call("review", lambda: store.approve(key, base, report) if accept else None,
                          lambda result: result or "refused")

    def commit(key):
        return meter.call("append", lambda: store.append(key), lambda result: f"{key} → {result}")

    # Both workers finish preparation on R1 before either tries to commit.
    for channel, key in keys.items():
        line = read_channel(meter, channel, channel, original["report"]["period"], DOCS)
        if line is None:
            raise ValueError("Invalid export")
        patches[channel] = line
        review(key, original["id"], replace_line(original, original, line))

    second = "site" if first == "market" else "market"
    commit(keys[first])
    outcome = commit(keys[second])
    if outcome == "conflict" and after != "stop":
        latest = meter.call("journal", store.latest, lambda row: row["id"])
        merged = replace_line(latest, original, patches[second])
        if review("AMS", latest["id"], merged, accept=after == "approve"):
            outcome = commit("AMS")
        else:
            outcome = "refused"

    rows = store.rows
    replaced = {r["replaces"] for r in rows}
    heads = [r["id"] for r in rows if r["id"] not in replaced]
    active = current(rows) if len(heads) == 1 else None
    expected = {"period": "2027-05", "missing": [], "total": 95,
                "lines": {c: {"channel": c, "source": DOCS[c]["id"], "value": DOCS[c]["value"]}
                          for c in ("site", "market")}}
    complete = bool(active and same_content(indexed_report(active["report"], "channel"), expected)
                    and active["approval"]["base"] == active["replaces"]
                    and same_content(active["approval"]["report"], active["report"]))
    return {"mode": mode, "spent": meter.spent, "outcome": outcome, "heads": heads,
            "complete": complete, "registry": rows, "trace": meter.trace}


def compare(first="market", after="approve"):
    if first not in DOCS or after not in ("stop", "approve", "refuse"):
        raise ValueError("Choose a writer and a response to a conflict")
    original, spent = registered_t1()
    return [execute(original, spent, mode, first, after) for mode in ("independent", "guarded")]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--first", choices=DOCS, default="market")
    parser.add_argument("--after", choices=("stop", "approve", "refuse"), default="approve")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--bundle", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.bundle:
        print(json.dumps({f"{first}/{after}": compare(first, after)
                          for first in DOCS for after in ("stop", "approve", "refuse")}))
    else:
        runs = compare(args.first, args.after)
        if args.json:
            print(json.dumps(runs, indent=2, ensure_ascii=False))
        else:
            for result in runs:
                print(result["mode"], "·", result["spent"], "/ 15")
                for event in result["trace"]:
                    if event["op"] in ("append", "journal", "review"):
                        print(" ", event["spent"], event["op"], event["detail"])
                for row in result["registry"]:
                    report = row["report"]
                    a, b = report["lines"]
                    print(" ", row["id"], "replaces", row["replaces"] or "-", row["approval"]["id"],
                          "·", a["value"], "+", b["value"], "=", report["total"])
                print("  heads", *result["heads"], "· complete", result["complete"])
