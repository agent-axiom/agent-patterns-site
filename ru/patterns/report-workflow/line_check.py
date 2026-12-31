"""A correct total with the shortage assigned to the wrong lot."""

from copy import deepcopy
from experiment import indexed_report, same_content
from receiving import CASES, execute, grade


def shift(units=4):
    case = deepcopy(CASES["P10"])
    case["counts"]["A"]["qty"] -= units
    case["counts"]["B"]["qty"] += units
    return execute("P10", case, "checked", 6)


def check(row):
    posted = row["registry"][0]
    entry = posted["report"]
    indexed = indexed_report(entry, "slip")
    slips = indexed["lines"] if indexed else {}
    return {
        "A": slips.get("A", {}).get("qty"), "B": slips.get("B", {}).get("qty"),
        "total_ok": same_content([row["stock"], entry["open"]], [96, 4]),
        "approved": same_content(posted["approval"]["report"], entry),
        **grade(row),
    }


if __name__ == "__main__":
    for moved in (0, 4):
        print(check(shift(moved)))
