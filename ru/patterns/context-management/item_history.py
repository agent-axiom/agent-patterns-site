"""Measure saved state and rereads when an item instruction disappears."""

import argparse
import json
import sys

from change_log import scenario
from experiment import DEFAULT_DATA, decision, read_context
from message_versions import CABLE, EDITS


def measure(state):
    seen = set()

    def size(obj):
        if id(obj) in seen:
            return 0
        seen.add(id(obj))
        total = sys.getsizeof(obj)
        if isinstance(obj, dict):
            total += sum(size(k) + size(v) for k, v in obj.items())
        elif isinstance(obj, tuple):
            total += sum(size(v) for v in obj)
        return total

    encoded = json.dumps(state, ensure_ascii=False, separators=(",", ":"))
    return {"object_bytes": size(state), "json_bytes": len(encoded.encode("utf-8"))}


def build(messages, cursor, items, history):
    groups = {}
    for msg in messages:
        parsed = decision(msg, items)
        if parsed is not None:
            sku, action = parsed
            groups.setdefault(sku, []).append((msg["id"], msg["version"], action))
    return {
        "cursor": cursor,
        "order": tuple(m["id"] for m in messages),
        "index": {k: tuple(v if history else v[-1:]) for k, v in groups.items()},
    }


def revise(state, msg, items, history):
    key = msg["id"]
    current = decision(msg, items)
    index = {}
    for sku, rows in state["index"].items():
        kept = tuple(r for r in rows if r[0] != key)
        if not history and len(kept) < len(rows):
            if current is None or current[0] != sku:
                return None
        if kept:
            index[sku] = kept
    if current is not None:
        sku, action = current
        entry = (key, msg["version"], action)
        rows = index.get(sku, ()) + (entry,)
        pos = {k: i for i, k in enumerate(state["order"])}
        ordered = tuple(sorted(rows, key=lambda r: pos[r[0]]))
        index[sku] = ordered if history else ordered[-1:]
    return index


def update(state, event, head, read, items, history):
    """One edit at a time, fixed message order, one consistent snapshot."""
    if head <= state["cursor"]:
        raise ValueError("Expected a newer snapshot")
    cache = {}
    if event and event["seq"] == head == state["cursor"] + 1:
        key = event["id"]
        if key not in state["order"]:
            raise ValueError("Expected an edit to an existing message")
        msg = cache[key] = read(key)
        if msg["version"] == event["version"]:
            index = revise(state, msg, items, history)
            if index is not None:
                return {**state, "index": index, "cursor": head}, "patch"
    for key in state["order"]:
        if key not in cache:
            cache[key] = read(key)
    messages = [cache[key] for key in state["order"]]
    return build(messages, head, items, history), "rebuild"


def reference(snapshot, items):
    actions, basis = read_context(list(snapshot.values()), items)
    answers = {}
    for sku, key in basis.items():
        source = f"{key}@{snapshot[key]['version']}" if key is not None else None
        answers[sku] = [actions[sku], source]
    return answers


def resolve(state, items):
    index = state["index"]
    answers = {}
    for sku in items:
        rows = index.get(sku) or index.get("*")
        if rows:
            key, version, action = rows[-1]
            answers[sku] = [action, f"{key}@{version}"]
        else:
            answers[sku] = ["unknown", None]
    return answers


def compare(data, edits, case_id="C9", extra=0, gap=False):
    if case_id not in ("C9", "C11") or extra < 0:
        raise ValueError("Expected C9 or C11 and a nonnegative number of extra instructions")
    items = [item["id"] for item in data["items"]]
    before, cursor, after, _ = scenario(data, edits, "C9")
    if extra:
        earlier = {
            f"X{i}": {"id": f"X{i}", "role": "клиент", "version": 1,
                      "text": "К-42 — заменить."}
            for i in range(extra)
        }
        before = {**earlier, **before}
    changes = [after["M24"]]
    if case_id == "C11":
        changes.insert(0, dict(before["E07"], version=2, text="На кабеле есть бирка."))
    states = {mode: build(list(before.values()), cursor, items, mode == "history")
              for mode in ("last", "history")}
    report = {"case": case_id, "messages": len(before), "steps": []}
    snapshot = before.copy()
    for seq, msg in enumerate(changes, cursor + 1):
        snapshot[msg["id"]] = msg
        event = {"seq": seq, "id": msg["id"], "version": msg["version"]}
        step = {"head": seq, "event": None if gap else event}
        for mode in states:
            state = states[mode]
            opened = []

            def read(key):
                opened.append(key)
                return snapshot[key]

            updated, reason = update(state, step["event"], seq, read, items, mode == "history")
            states[mode] = updated
            step[mode] = {
                "before": measure(state), "after": measure(updated),
                "cable_before": state["index"].get(CABLE, ()),
                "cable_after": updated["index"].get(CABLE, ()),
                "answers": resolve(updated, items), "reason": reason,
                "reads": len(opened), "opened": opened,
            }
        # The full transcript is used for grading only after both runs.
        expected = reference(snapshot, items)
        step["correct"] = all(step[m]["answers"] == expected for m in states)
        report["steps"].append(step)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=("C9", "C11"), default="C9")
    parser.add_argument("--extra", type=int, default=0, help="earlier cable instructions")
    parser.add_argument("--gap", action="store_true", help="omit log entries")
    parser.add_argument("--lang", choices=("ru", "en"), default="en")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    if args.extra < 0:
        parser.error("--extra must be nonnegative")
    data = json.loads(DEFAULT_DATA.read_text(encoding="utf-8"))
    edits = {c["id"]: c["edit"] for c in json.loads(EDITS.read_text(encoding="utf-8"))}
    report = compare(data, edits, args.case, args.extra, args.gap)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return
    ru = args.lang == "ru"
    print(report["case"], "Сообщений:" if ru else "Messages:", report["messages"])
    for step in report["steps"]:
        print(f"head={step['head']} · correct={step['correct']}")
        for mode in ("last", "history"):
            run = step[mode]
            action, source = run["answers"][CABLE]
            if ru:
                action = {"keep": "оставить", "replace": "заменить"}[action]
            print(f"  {mode}: {action} [{source}] · reads={run['reads']} · {run['reason']}")
            for unit in ("object_bytes", "json_bytes"):
                print(f"    {unit}: {run['before'][unit]} → {run['after'][unit]}")


if __name__ == "__main__":
    main()
