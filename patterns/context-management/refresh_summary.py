"""Compare a saved summary with one updated from an append-only conversation."""

import argparse
import json

from experiment import DEFAULT_DATA, chars, compact, history_for, read_context, score


def refresh(saved, history, items):
    end = len(history)
    if not 0 <= saved["through"] <= end:
        raise ValueError("Invalid history position")
    new = history[saved["through"]:end]
    rows = compact(saved["rows"] + new, items, len(items))
    return {"through": end, "rows": rows}


def evaluate(snapshot, items, expected):
    rows = snapshot["rows"]
    decisions, basis = read_context(rows, items)
    run = {"context": rows, "decisions": decisions, "basis": basis}
    return {
        "through": snapshot["through"], "chars": chars(rows),
        **run, "score": score(run, expected, items),
    }


def compare(data, case_id="C4", through=31):
    scenario = next(s for s in data["scenarios"] if s["id"] == case_id)
    history = history_for(data, scenario)
    if not 0 <= through <= len(history):
        raise ValueError(f"Expected --through between 0 and {len(history)}")
    items = [item["id"] for item in data["items"]]
    saved = {"through": through, "rows": compact(history[:through], items, slots=len(items))}
    updated = refresh(saved, history, items)
    return {
        "case": case_id,
        "new": [msg["id"] for msg in history[through:]],
        "saved": evaluate(saved, items, scenario["expected"]),
        "updated": evaluate(updated, items, scenario["expected"]),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=("C2", "C4"), default="C4")
    parser.add_argument("-n", "--through", type=int, default=31, help="messages already processed")
    parser.add_argument("--lang", choices=("ru", "en"), default="en")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    data = json.loads(DEFAULT_DATA.read_text(encoding="utf-8"))
    try:
        report = compare(data, args.case, args.through)
    except ValueError as exc:
        parser.error(str(exc))
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return

    ru = args.lang == "ru"
    actions = {"keep": "оставить", "replace": "заменить", "unknown": "неизвестно"}
    print(report["case"], "Новые реплики:" if ru else "New messages:",
          ", ".join(report["new"]) or "—")
    for mode in ("saved", "updated"):
        row = report[mode]
        print(f"{mode} · through={row['through']} · chars={row['chars']}")
        for sku, action in row["decisions"].items():
            print(f"  {sku} · {actions[action] if ru else action} [{row['basis'][sku] or '—'}]")
        counts = row["score"]
        print("  Действия:" if ru else "  Actions:", f"{counts['correct']}/{counts['total']}",
              "· С основанием:" if ru else "· With latest source:",
              f"{counts['basis_correct']}/{counts['total']}")


if __name__ == "__main__":
    main()
