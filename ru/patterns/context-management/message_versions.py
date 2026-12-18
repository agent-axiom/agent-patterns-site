"""Refresh a summary after an in-place edit to the C2 conversation."""

import argparse
import json
from pathlib import Path

from experiment import DEFAULT_DATA, chars, compact, history_for, read_context
from refresh_summary import refresh

EDITS = Path(__file__).with_name("edits.json")
CABLE = "К-42"


def versions(messages):
    return [[m["id"], m["version"]] for m in messages]


def by_version(saved, history, items):
    current = versions(history)
    n = saved["through"]
    if current[:n] != saved["versions"]:
        saved = {"through": 0, "rows": []}
    updated = refresh(saved, history, items)
    updated["versions"] = current
    return updated, len(history) - saved["through"]


def summarize(snapshot, items, reads):
    rows = snapshot["rows"]
    actions, basis = read_context(rows, items)
    refs = {key: f"{key}@{version}" for key, version in versions(rows)}
    return {
        "reads": reads, "chars": chars(rows), "context": rows,
        "decisions": actions,
        "sources": {sku: refs.get(key) for sku, key in basis.items()},
    }


def compare(data, case):
    items = [item["id"] for item in data["items"]]
    c2 = next(s for s in data["scenarios"] if s["id"] == "C2")
    before = [dict(msg, version=1) for msg in history_for(data, c2)]
    saved = {
        "through": len(before),
        "rows": compact(before, items, len(items)),
        "versions": versions(before),
    }
    history = before.copy()
    edit = case["edit"]
    if edit:
        i = c2["order"].index(edit["id"])
        history[i] = dict(before[i], text=edit["text"], version=2)

    counted = refresh(saved, history, items)
    checked, reads = by_version(saved, history, items)
    results = {
        "count": summarize(counted, items, len(history) - saved["through"]),
        "version": summarize(checked, items, reads),
    }
    for result in results.values():
        action, source = case["expected_cable"]
        result["action_ok"] = result["decisions"][CABLE] == action
        result["source_ok"] = result["sources"][CABLE] == source
    return {
        "case": case["id"], "before": len(before), "after": len(history),
        "edit": edit, **results,
    }


def main():
    data = json.loads(DEFAULT_DATA.read_text(encoding="utf-8"))
    cases = json.loads(EDITS.read_text(encoding="utf-8"))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=[c["id"] for c in cases])
    parser.add_argument("--lang", choices=("ru", "en"), default="en")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    reports = [compare(data, c) for c in cases if not args.case or c["id"] == args.case]
    if args.json:
        print(json.dumps(reports, ensure_ascii=False, indent=2))
        return

    ru = args.lang == "ru"
    actions = {"replace": "заменить", "keep": "оставить"}
    for report in reports:
        print(f"{report['case']} · {report['before']} → {report['after']} · {CABLE}")
        for policy in ("count", "version"):
            row = report[policy]
            action = row["decisions"][CABLE]
            print(f"  {policy}: {actions[action] if ru else action} [{row['sources'][CABLE]}]"
                  f" · chars={row['chars']} · reads={row['reads']}")


if __name__ == "__main__":
    main()
