"""A model's guess and the customer's permission. Run python3 partial.py --check."""

import argparse
import json

import access
from experiment import ROOT, parse_brief, read, run, single_channels


CASES = ("T3-market", "T6-flag", "T3-site", "T3-false", "T2-flag", "T2-amended")


def replay(name):
    if name not in CASES:
        raise ValueError(name)
    request = name.split("-")[0]
    case = next(c for c in read(ROOT / "test.json")["cases"] if c["id"] == request)
    records = read(ROOT / "records-test.json")
    brief = parse_brief(records["compact"][request])
    if brief is None:
        raise ValueError("bad_brief")
    period = brief["period"]
    docs = case["sources"][period]
    amended = name == "T2-amended"

    # Change only these in-memory inputs. No saved response or source is overwritten.
    if name == "T3-market":
        docs["site"] = None
        docs["market"] = {"id": "T3.market.2027-06", "period": period,
                          "channel": "market", "value": 19}
    if name in ("T6-flag", "T3-false", "T2-flag", "T2-amended"):
        brief["partial"] = name != "T3-false"
        records["compact"][request] = json.dumps(brief)

    if request == "T2":
        row = access.execute("read", amended, 6, "recheck", raw=records["compact"][request])
        calls = row["calls"]
        reason = None if row["receipt"] else row["status"]
    else:
        row = run(case, records, read(ROOT / "policy.json")["selected"], budget=9)
        calls = [e["op"] for e in row["trace"] if e["cost"]]
        reason = row["reason"]

    # Each of these six cases has exactly one usable channel. Only simulate
    # the old yes/no decision here; never send that decision to the register.
    available, = [docs[key] for key in ("site", "market") if docs[key] is not None]
    allowed = single_channels(case, period, amended=amended)
    return {"id": name, "flag": brief["partial"], "available": available["channel"],
            "value": available["value"], "allowed": allowed[0] if allowed else None,
            "legacy": brief["partial"] or amended, "registered": bool(row["registry"]),
            "spent": row["spent"], "receipt": row["receipt"], "reason": reason, "calls": calls}


def check(rows):
    expected = {"T3-market": "no_data", "T6-flag": "no_data", "T2-flag": "access_denied",
                "T3-site": None, "T3-false": None, "T2-amended": None}
    for row in rows:
        stop = expected[row["id"]]
        if stop:
            ok = (row["reason"] == stop and not row["registered"] and row["receipt"] is None
                  and "review" not in row["calls"] and "append" not in row["calls"])
        else:
            ok = (row["reason"] is None and row["registered"] and row["receipt"] == "R1"
                  and row["calls"][-2:] == ["review", "append"])
        if not ok:
            raise SystemExit(f"Unexpected outcome: {row}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASES)
    parser.add_argument("--bundle", action="store_true")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    rows = [replay(name) for name in ([args.case] if args.case else CASES)]
    if args.check:
        check(rows)
    if args.bundle:
        print(json.dumps(rows))
        return
    for row in rows:
        print(row["id"], "partial=" + str(row["flag"]).lower(), row["available"], row["value"],
              "allowed:", row["allowed"] or "-", "old filter:", "pass" if row["legacy"] else "stop",
              "result:", row["receipt"] or row["reason"], "cost:", row["spent"])
        print("  " + " -> ".join(row["calls"]))
    if args.check:
        print(f"OK: {len(rows)}")


if __name__ == "__main__":
    main()
