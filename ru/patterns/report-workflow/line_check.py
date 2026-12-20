"""A correct total with the shortage assigned to the wrong lot."""

from copy import deepcopy
from receiving import CASES, execute, grade


def shift(units=4):
    case = deepcopy(CASES["P10"])
    case["counts"]["A"]["qty"] -= units
    case["counts"]["B"]["qty"] += units
    return execute("P10", case, "checked", 6)


def check(row):
    posted = row["registry"][0]
    entry = posted["report"]
    return {
        "A": entry["lines"][0]["qty"], "B": entry["lines"][1]["qty"],
        "total_ok": row["stock"] == 96 and entry["open"] == 4,
        "approved": posted["approval"]["report"] == entry,
        **grade(row),
    }


if __name__ == "__main__":
    for moved in (0, 4):
        print(check(shift(moved)))
