"""C12. Replay two storage policies offline before choosing one for the order."""

import argparse
import json
from pathlib import Path

from item_history import build, measure, reference, resolve, update


DATA = Path(__file__).with_suffix(".json")


def replay(case, history, complete):
    items = case["items"]
    snapshot = {m["id"]: m for m in case["messages"]}
    state = build(list(snapshot.values()), 0, items, history)
    sizes = [measure(state)["json_bytes"]]
    steps = []
    for head, edit in enumerate(case["edits"], 1):
        # The store commits the edit even if its notification is lost.
        key = edit["id"]
        snapshot[key] = {
            **snapshot[key],
            "version": edit["version"],
            "text": edit["text"],
        }
        event = None
        if complete or not edit.get("missing_event"):
            event = {"seq": head, "id": key, "version": edit["version"]}
        opened = []

        def read(message_id):
            opened.append(message_id)
            return snapshot[message_id]

        state, method = update(state, event, head, read, items, history)
        answers = resolve(state, items)
        # The grader reads the full snapshot for free, using the same
        # one-instruction parser. See two_commands.py for independent labels.
        if answers != reference(snapshot, items) or state["cursor"] != head:
            raise ValueError(f"Stale decision, source or cursor at step {head}")
        sizes.append(measure(state)["json_bytes"])
        steps.append(
            dict(
                head=head,
                event=event,
                method=method,
                opened=opened,
                reads=len(opened),
                answers=answers,
            )
        )
    return dict(sizes=sizes, steps=steps, reads=sum(s["reads"] for s in steps))


def compare(case, limit, complete=False):
    # Simulate both paths through the end, even if a snapshot would not fit.
    runs = {
        name: replay(case, name == "history", complete) for name in ("last", "history")
    }
    for run in runs.values():
        run["overflow"] = next(
            (i for i, size in enumerate(run["sizes"]) if size > limit), None
        )
    eligible = [name for name, run in runs.items() if run["overflow"] is None]
    choice = min(
        eligible,
        key=lambda name: (runs[name]["reads"], max(runs[name]["sizes"])),
        default=None,
    )
    return dict(
        case=case["case"], limit=limit, complete=complete, runs=runs, choice=choice
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--limit", type=int, default=192, help="bytes per saved JSON state"
    )
    parser.add_argument(
        "--complete", action="store_true", help="deliver every log event"
    )
    parser.add_argument("--lang", choices=["en", "ru"], default="en")
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--plan", action="store_true", help="show only storage sizes")
    output.add_argument("--json", action="store_true")
    args = parser.parse_args()
    if args.limit < 0:
        parser.error("--limit must be nonnegative")
    result = compare(
        json.loads(DATA.read_text(encoding="utf-8")), args.limit, args.complete
    )
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return
    ru = args.lang == "ru"
    actions = {"keep": "оставить", "replace": "заменить", "unknown": "неизвестно"}
    print("C12 ·", "лимит в байтах" if ru else "byte limit", args.limit)
    for name, run in result["runs"].items():
        print(name, "·", " → ".join(map(str, run["sizes"])))
        if args.plan:
            continue
        if run["overflow"] is not None:
            print(
                "  Лимит превышен на шаге" if ru else "  Over budget at step",
                run["overflow"],
                "·",
                "только симуляция" if ru else "simulation only",
            )
        for step in run["steps"]:
            event = step["event"]
            label = event["id"] if event else ("пропуск" if ru else "gap")
            decisions = ", ".join(
                f"{sku} {actions[action] if ru else action} [{source}]"
                for sku, (action, source) in step["answers"].items()
            )
            print(
                f"  {step['head']} {label} · {step['method']} · reads={step['reads']} · {decisions}"
            )
        print("  Всего чтений" if ru else "  Total reads", run["reads"])
    if not args.plan:
        print(
            "Выбор" if ru else "Choice", result["choice"] or ("стоп" if ru else "stop")
        )


if __name__ == "__main__":
    main()
