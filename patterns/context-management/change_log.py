"""Full rebuild vs. a change log for edits at fixed conversation positions."""

import argparse
import json

from experiment import DEFAULT_DATA, compact, decision, history_for
from message_versions import CABLE, EDITS, summarize


def patch(rows, changed, positions, items):
    candidates = {row["id"]: row for row in rows}
    for msg in changed:
        key = msg["id"]
        old = candidates.get(key)
        if old is not None:
            sku, _ = decision(old, items)
            current = decision(msg, items)
            if current is None or current[0] != sku:
                return None
        candidates[key] = msg
    keys = sorted(candidates, key=positions.get)
    ordered = [candidates[k] for k in keys]
    return compact(ordered, items, len(items))


def update(saved, log, head, read, items):
    """The log and read() refer to the same snapshot. No moves or deletions."""
    if head < saved["cursor"]:
        raise ValueError("The snapshot predates the saved summary")
    order = saved["order"]
    positions = {key: i for i, key in enumerate(order)}
    cache = {}

    def rebuild(reason):
        for key in order:
            if key not in cache:
                cache[key] = read(key)
        return compact([cache[k] for k in order], items, len(items)), reason

    expected = range(saved["cursor"] + 1, head + 1)
    if [event["seq"] for event in log] != list(expected):
        return rebuild("gap")
    latest = {event["id"]: event["version"] for event in log}
    for key, version in latest.items():
        if key not in positions:
            raise ValueError("Only edits to existing messages are supported")
        cache[key] = read(key)
        if cache[key]["version"] != version:
            return rebuild("version_mismatch")

    rows = patch(saved["rows"], cache.values(), positions, items)
    if rows is None:
        return rebuild("lost_source")
    return rows, "patch" if log else "unchanged"


def scenario(data, edits, case_id):
    c2 = next(s for s in data["scenarios"] if s["id"] == "C2")
    before = {m["id"]: dict(m, version=1) for m in history_for(data, c2)}
    cursor = 0
    if case_id == "C9":
        # Start from C8, then restore the original parking text as revision 3.
        edit = {"id": "M24", "text": before["M24"]["text"]}
        before["M24"] = dict(before["M24"], **edits["C8"], version=2)
        cursor = 1
    elif case_id == "C10":
        edit = {"id": "M12", "text": before["M12"]["text"] + " К-42 — заменить."}
    else:
        edit = edits[case_id]
    after = before.copy()
    log = []
    if edit:
        key = edit["id"]
        version = before[key]["version"] + 1
        after[key] = dict(before[key], **edit, version=version)
        log.append({"seq": cursor + 1, "id": key, "version": version})
    return before, cursor, after, log


def compare(data, edits, case_id, gap=False):
    items = [item["id"] for item in data["items"]]
    before, cursor, after, log = scenario(data, edits, case_id)
    saved = {
        "order": list(before), "cursor": cursor,
        "rows": compact(list(before.values()), items, len(items)),
    }
    head = cursor + len(log)
    if gap:
        log = log[1:]
    result = {"case": case_id, "cursor": cursor, "head": head, "log": log,
              "saved": saved["rows"]}
    for mode in ("full", "journal"):
        opened = []

        def read(key):
            opened.append(key)
            return after[key]

        if mode == "full":
            rows = compact([read(key) for key in after], items, len(items))
            reason = "rebuild"
        else:
            rows, reason = update(saved, log, head, read, items)
        run = summarize({"rows": rows}, items, len(opened))
        result[mode] = {**run, "opened": opened, "reason": reason}
    result["same"] = result["full"]["context"] == result["journal"]["context"]
    return result


def main():
    data = json.loads(DEFAULT_DATA.read_text(encoding="utf-8"))
    edits = {c["id"]: c["edit"] for c in json.loads(EDITS.read_text(encoding="utf-8"))}
    cases = [*edits, "C9", "C10"]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=cases)
    parser.add_argument("--gap", action="store_true", help="omit the first log event")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--lang", choices=("ru", "en"), default="en")
    args = parser.parse_args()
    reports = [compare(data, edits, key, args.gap)
               for key in cases if not args.case or key == args.case]
    if args.json:
        print(json.dumps(reports, ensure_ascii=False, indent=2))
        return
    actions = {"replace": "заменить", "keep": "оставить"}
    for report in reports:
        print(f"{report['case']} · {CABLE} · same={report['same']}")
        for mode in ("full", "journal"):
            run = report[mode]
            action = run["decisions"][CABLE]
            label = actions[action] if args.lang == "ru" else action
            print(f"  {mode}: {label} [{run['sources'][CABLE]}]"
                  f" · reads={run['reads']} · {run['reason']}")


if __name__ == "__main__":
    main()
