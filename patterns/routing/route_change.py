"""Replay P1–P6 with one extra routing keyword, leaving cases.json untouched."""

import argparse
import json
from copy import deepcopy
from pathlib import Path

from compare import tokens
from compare_two_tasks import MODES, compare_two_tasks

ROOT = Path(__file__).resolve().parent


def compare_change(base, cases):
    edited = deepcopy(base)
    rule = next(r for r in edited["routes"] if r["collection_id"] == "integration")
    if "выгрузка" in tokens(" ".join(rule["keywords"])):
        raise ValueError("Run from the original example / Запустите из исходной папки с примером")
    rule["keywords"].append("выгрузка")
    return {
        "before": compare_two_tasks(base, cases),
        "after": compare_two_tasks(edited, cases),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="Print both complete reports")
    args = parser.parse_args()
    base = json.loads((ROOT / "cases.json").read_text(encoding="utf-8"))
    cases = json.loads((ROOT / "two_tasks.json").read_text(encoding="utf-8"))["cases"]
    try:
        reports = compare_change(base, cases)
    except ValueError as error:
        parser.error(str(error))
    if args.json:
        print(json.dumps(reports, ensure_ascii=False, indent=2))
        return

    before, after = reports["before"], reports["after"]
    for mode in MODES:
        old, new = before["totals"][mode], after["totals"][mode]
        print(f"{mode}: complete {old['complete']}/{len(cases)} → {new['complete']}/{len(cases)}, "
              f"covered {old['covered']}/{2 * len(cases)} → {new['covered']}/{2 * len(cases)}, "
              f"articles_scored {old['articles_scored']} → {new['articles_scored']}")
        for a, b in zip(before["cases"], after["cases"], strict=True):
            left, right = a["results"][mode], b["results"][mode]
            if left != right:
                print(f"  {a['id']} covered: {left['covered']} → {right['covered']} "
                      f"({left['articles_scored']} → {right['articles_scored']})")


if __name__ == "__main__":
    main()
