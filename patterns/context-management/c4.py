"""Chapter 11. Replay C4 by varying the character cap or the position of R12, offline."""

import argparse
from copy import deepcopy
import json

from experiment import ACTION, DEFAULT_DATA, compare

CABLE = "К-42"


def replay(data, limits=(256, 264)):
    expected = next(s["expected"] for s in data["scenarios"] if s["id"] == "C4")
    rows = []
    for limit in limits:
        case, = compare(data, "C4", char_limit=limit)["results"]
        for mode in ("summary", "select"):
            run = case[mode]
            action, basis = run["decisions"][CABLE], run["basis"][CABLE]
            rows.append({
                "limit": limit, "mode": mode, "used": run["chars"],
                "messages": [m["id"] for m in run["context"]],
                "action": action, "basis": basis,
                "action_ok": action == expected["decisions"][CABLE],
                "basis_ok": basis == expected["basis"][CABLE],
                "correct": run["score"]["correct"],
                "grounded": run["score"]["basis_correct"],
                "total": run["score"]["total"],
            })
    return rows


def compare_positions(data, limits=(383,)):
    """Move only R12, keeping the same case, budget and grading key."""
    moved = deepcopy(data)
    order = next(s["order"] for s in moved["scenarios"] if s["id"] == "C4")
    original = order.index("R12") + 1
    order.remove("R12")
    order.insert(order.index("E07") + 1, "R12")
    early = order.index("R12") + 1
    return [
        dict(row, position=position)
        for limit in limits
        for version, position in ((data, original), (moved, early))
        for row in replay(version, [limit])
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lang", choices=("ru", "en"), default="en")
    parser.add_argument("--chars", type=int, nargs="+")
    parser.add_argument("--positions", action="store_true",
                        help="Compare R12 at the end and just after E07 (default cap 383)")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    if args.chars and min(args.chars) < 0:
        parser.error("Character limits must be nonnegative")
    data = json.loads(DEFAULT_DATA.read_text(encoding="utf-8"))
    run = compare_positions if args.positions else replay
    rows = run(data, args.chars) if args.chars else run(data)
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return
    ru = args.lang == "ru"
    modes = {"summary": "Сводка", "select": "Фрагменты"} if ru else {
        "summary": "Summary", "select": "Excerpts"}
    check = ("нет", "да") if ru else ("no", "yes")
    print("C4 · К-42")
    for r in rows:
        if args.positions and r["mode"] == "summary":
            label = "Позиция R12" if ru else "R12 position"
            print(f'\n{label} · {r["position"]}')
        action = ACTION[r["action"]] if ru else r["action"]
        basis = r["basis"] or "—"
        print(f'{modes[r["mode"]]} {r["used"]}/{r["limit"]}  {", ".join(r["messages"])}')
        print(f'  {action} [{basis}]')
        if ru:
            print(f'  Действие верно? {check[r["action_ok"]]}. Последнее основание? {check[r["basis_ok"]]}.')
            print(f'  Весь заказ: верно {r["correct"]}/{r["total"]}, с основанием {r["grounded"]}/{r["total"]}.')
        else:
            print(f'  Correct action? {check[r["action_ok"]]}. Latest evidence? {check[r["basis_ok"]]}.')
            print(f'  Order: correct {r["correct"]}/{r["total"]}, with evidence {r["grounded"]}/{r["total"]}.')


if __name__ == "__main__":
    main()
