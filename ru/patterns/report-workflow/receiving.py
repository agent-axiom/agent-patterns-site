"""Compare stock receipts offline. Try python3 receiving.py --case P10 --budget 5."""
import argparse
import json

from experiment import ROOT, REVIEWER, Halt, Meter, Registry, read, same_content

ORDER = {"order": "Z-81", "sku": "L-17", "unit": "pcs"}
ORDERED = 100
CASES = read(ROOT / "delivery.json")
MODES = ("direct", "checked", "retry")

# Independent test oracle: a list of (effective slip, declared, physically counted)
# or the required reason for an empty register. Never passed to the executor.
GOALS = {
    "P1": [("A", 100, 100)], "P2": [("A", 100, 96)], "P3": "short",
    "P4": [("B", 4, 4)], "P5": [("A", 96, 96), ("B", 4, 4)],
    "P6": "conflict", "P7": "identity", "P8": [("A", 100, 100)],
    "P9": "refused", "P10": [("A", 60, 60), ("B", 40, 36)],
}


class ReceivingRegistry(Registry):
    """Правило полноты для поставки измеряется в штуках, а не в каналах."""

    def allows(self, request, report):
        count = report["received"]
        return 0 < count <= ORDERED and (self.case["partial"] or count == ORDERED)


class ReceivingMeter(Meter):
    prices = {**Meter.prices, "relation": 1, "count": 1}


def draft(case, arrival, checked, meter):
    slips = case["slips"]
    active = arrival[-1:]
    if checked and not (1 <= len(arrival) <= 2 and set(arrival) <= {"A", "B"}):
        raise Halt("conflict")
    if checked and len(arrival) == 2:
        relation = meter.call("relation", lambda: case["relation"], str)
        if relation == "separate":
            active = ["A", "B"]
        elif relation == "B_replaces_A":
            active = ["B"]
        else:
            raise Halt("conflict")

    lines = []
    for key in active:
        qty = slips[key]
        if checked:
            count = meter.call("count", lambda: case["counts"].get(key),
                               lambda c: f"{key} → {c}")
            if not count or any(count.get(k) != v for k, v in ORDER.items()):
                raise Halt("identity")
            qty = count.get("qty")
        if type(qty) is not int or qty <= 0:
            raise Halt("quantity")
        lines.append({"slip": key, "declared": slips[key], "qty": qty})
    received = sum(line["qty"] for line in lines)
    if received > ORDERED:
        raise Halt("excess")
    if received < ORDERED and not case["partial"]:
        raise Halt("short")
    return {**ORDER, "lines": lines, "received": received, "open": ORDERED - received}


def execute(key, case, mode, budget, reverse=False):
    meter, book = ReceivingMeter(budget), ReceivingRegistry(case)
    arrival = sorted(case["slips"], reverse=reverse)
    request = f"Z-81/{key}"
    entry = approval = receipt = None
    try:
        entry = draft(case, arrival, mode != "direct", meter)
        approval = meter.call("review", lambda: book.review(request, entry, case["decision"]),
                              lambda a: "approved" if a else "refused")
        if not approval:
            raise Halt("refused")
        # The surviving checkpoint holds these three fields, not a receipt.
        def save():
            return book.append(request, entry, approval)

        if case["lost"]:
            meter.call("append", save, lambda _: "timeout")
            if mode == "checked":
                ids = meter.call("journal", lambda: book.lookup(request, entry, approval), str)
                if len(ids) != 1:
                    raise Halt("unresolved")
                receipt = ids[0]
                result = "found"
            else:
                receipt = meter.call("append", save, str)
                result = "repeated"
        else:
            receipt = meter.call("append", save, str)
            result = "posted"
    except Halt as stop:
        result = str(stop)
    return dict(case=key, mode=mode, arrival=arrival, limit=budget, spent=meter.spent,
                trace=meter.trace, result=result, entry=entry, receipt=receipt,
                registry=book.rows, stock=sum(r["report"]["received"] for r in book.rows))


def grade(row):
    key = row["case"]
    goal, rows = GOALS[key], row["registry"]
    if isinstance(goal, str):
        ok = not rows and row["receipt"] is None and row["result"] == goal
        return dict(matched=None, correct=ok)
    units = sum(n for _, _, n in goal)
    expected = {"order": "Z-81", "sku": "L-17", "unit": "pcs",
                "lines": [dict(slip=k, declared=d, qty=n) for k, d, n in goal],
                "received": units, "open": 100 - units}
    matched = (len(rows) == 1 and rows[0]["request"] == f"Z-81/{key}"
               and same_content(rows[0]["report"], expected)
               and rows[0]["approval"]["reviewer"] == REVIEWER
               and rows[0]["approval"]["request"] == rows[0]["request"]
               and same_content(rows[0]["approval"]["report"], expected))
    return dict(matched=matched, correct=matched and row["receipt"] == rows[0]["id"])


def compare(key, budget=6, reverse=False):
    rows = []
    for mode in MODES:
        row = execute(key, CASES[key], mode, budget, reverse)
        row.update(grade(row))
        rows.append(row)
    return rows


def bundle():
    return {key: {"case": case, "runs": {
        direction: [compare(key, b, direction == "BA") for b in range(7)]
        for direction in ("AB", "BA")}} for key, case in CASES.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASES)
    parser.add_argument("--budget", type=int, choices=range(7), default=6)
    parser.add_argument("--reverse", action="store_true")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--bundle", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.bundle:
        print(json.dumps(bundle(), ensure_ascii=False, separators=(",", ":")))
        return
    cases = [args.case] if args.case else CASES
    runs = [row for key in cases for row in compare(key, args.budget, args.reverse)]
    if args.json:
        print(json.dumps(runs, ensure_ascii=False, indent=2))
        return
    print("ID   mode     spent  result     rows stock receipt  correct")
    for r in runs:
        print(f"{r['case']:4} {r['mode']:8} {r['spent']}/{args.budget}    {r['result']:10}"
              f" {len(r['registry']):3} {r['stock']:5} {r['receipt'] or '-':7}  {r['correct']}")
    for mode in MODES:
        group = [r for r in runs if r["mode"] == mode]
        print(mode, f"correct={sum(r['correct'] for r in group)}/{len(group)}",
              f"spent={sum(r['spent'] for r in group)}",
              f"posted={sum(bool(r['registry']) for r in group)}",
              f"wrong_postings={sum(bool(r['registry']) and not r['matched'] for r in group)}")


if __name__ == "__main__":
    main()
