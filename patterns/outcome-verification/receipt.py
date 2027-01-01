"""Chapter 17. Check a touring show's listing and the row ID on its receipt."""

import argparse
import json


def token(value):
    return type(value) is str and value != "" and not any(c.isspace() for c in value)


def valid_listing(city, show, slot):
    return token(city) and token(show) and type(slot) is int and slot > 0


def snapshot(rows):
    """Return rows indexed by ID, or None for a malformed or ambiguous snapshot."""
    if type(rows) is not list:
        return None
    by_id = {}
    listings = set()
    for row in rows:
        if type(row) is not list or len(row) != 4:
            return None
        row_id, city, show, slot = row
        if not token(row_id) or not valid_listing(city, show, slot):
            return None
        if row_id in by_id or (city, show) in listings:
            return None
        by_id[row_id] = (city, show, slot)
        listings.add((city, show))
    return by_id


def result_id(case):
    """Check both snapshots independently of the receipt. No concurrent writers."""
    request = (case.get("city"), case.get("show"), case.get("slot"))
    if not valid_listing(*request):
        return None
    before = snapshot(case.get("before"))
    after = snapshot(case.get("after"))
    if before is None or after is None:
        return None
    if any(after.get(key) != row for key, row in before.items()):
        return None
    added = after.keys() - before.keys()
    for key, row in after.items():
        # Either the result was already present, or it was the only insertion.
        if row == request and (not added or added == {key}):
            return key
    return None


def verify(case):
    """The receipt must point to the unique result, even on a replay."""
    if type(case) is not dict:
        return False
    expected = result_id(case)
    return expected is not None and case.get("receipt") == expected


def example(replay=False):
    # Two independent, read-only inputs from the checker's point of view.
    old = ["o", "Y", "T", 2]
    new = ["n", "Z", "T", 1]
    return {
        "city": "Z", "show": "T", "slot": 1,
        "before": [old.copy(), new.copy()] if replay else [old.copy()],
        "after": [old, new],
    }


def compare(replay=False):
    data = example(replay)
    return {
        **data,
        "checks": [
            {"receipt": key, "rows_only": result_id(data) is not None,
             "with_receipt": verify({**data, "receipt": key})}
            for key in ("n", "o")
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lang", choices=("ru", "en"), default="en")
    parser.add_argument("--replay", action="store_true", help="The result already exists at restart")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    result = compare(args.replay)
    if args.json:
        print(json.dumps(result, indent=2))
        return
    ru = args.lang == "ru"
    for name, label in (("before", "До"), ("after", "После")):
        print(label if ru else name.title(), json.dumps(result[name]))
    print("Квитанция | Только строки | Строки и квитанция" if ru
          else "Receipt | Rows only | Rows and receipt")
    verdict = ("отказ", "зачёт") if ru else ("fail", "pass")
    for check in result["checks"]:
        print(check["receipt"], verdict[check["rows_only"]], verdict[check["with_receipt"]], sep=" | ")


if __name__ == "__main__":
    main()
