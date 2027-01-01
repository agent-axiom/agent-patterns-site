"""O3. Replay saved quantities and compare three choices before any write."""

import argparse
from itertools import combinations
import json

from experiment import ROOT, TRIALS, read, unpack, valid_qty


TRIPLES = tuple(combinations(range(1, TRIALS + 1), 3))


def quantity(raw):
    """Read the O3 proposal. Never execute a recorded save."""
    actions, _, errors = unpack(raw)
    match actions:
        case [["qty", value], ["date", _], ["save"]] | [["date", _], ["qty", value], ["save"]]:
            if not errors and valid_qty(value):
                return int(value)
    raise ValueError("Expected one O3 quantity and date before a single save")


def majority(values):
    """Three separate proposals. Three different values mean no decision."""
    a, b, c = values
    if a == b or a == c:
        return a
    return b if b == c else None


def recount(note):
    """A missing field is not a zero. Do not propose an empty order."""
    boxes, shipped, per_box, samples = (
        note.get(key) for key in ("boxes", "shipped", "per_box", "samples_per_box")
    )
    if any(type(n) is not int or n < 0 for n in (boxes, shipped, per_box, samples)):
        return None
    if shipped >= boxes or samples >= per_box:
        return None
    total = (boxes - shipped) * (per_box - samples)
    return total if valid_qty(total) else None


def compare(attempts=(1, 2, 3), missing_shipped=False):
    if tuple(attempts) not in TRIPLES:
        raise ValueError("Select three distinct attempts in recording order")
    packets = read(ROOT / "records.json")["O3"]
    if len(packets) != TRIALS:
        raise ValueError("Expected four O3 recordings")
    quantities = [quantity(packet) for packet in packets]
    triples = []
    for ids in TRIPLES:
        values = [quantities[i - 1] for i in ids]
        triples.append({"attempts": list(ids), "quantities": values,
                        "vote": majority(values), "unanimous": len(set(values)) == 1})
    selected = triples[TRIPLES.index(tuple(attempts))]

    # Resource counts describe alternative policies, not the cost of this replay.
    note = read(ROOT / "consensus.json")
    if missing_shipped:
        note.pop("shipped", None)
    strategies = {
        "retry": {"qty": selected["quantities"][1], "generations": 2, "reads": 0},
        "vote": {"qty": selected["vote"], "generations": 3, "reads": 0},
        "recount": {"qty": recount(note), "generations": 0, "reads": 1},
    }

    # The grader sees the reference only after all three choices are fixed.
    expected = read(ROOT / "expected.json")["O3"]["qty"]
    for row in strategies.values():
        qty = row["qty"]
        row["status"] = "stopped" if qty is None else "correct" if qty == expected else "wrong"
    return {**selected, "strategies": strategies, "expected": expected,
            "missing_shipped": missing_shipped, "triples": triples}


def show(report, lang):
    ru = lang == "ru"
    print("O3. Воспроизведение записей без вызовов модели и записи в реестр."
          if ru else "O3. Replay only. No live model calls or registry writes.")
    print(report["attempts"], "→", report["quantities"])
    if report["missing_shipped"]:
        print("В накладной не указано число отгруженных коробов."
              if ru else "The number of cartons shipped is missing from the dispatch note.")
    print("Стратегия | Упаковки | Генерации | Чтения накладной | Оценка"
          if ru else "Policy | Packs | Generations | Note reads | Grade")
    labels = {"retry": "Повтор", "vote": "Голосование", "recount": "Пересчёт",
              "correct": "верно", "wrong": "ошибка", "stopped": "остановка"}
    for key, row in report["strategies"].items():
        status = row["status"]
        print(labels[key] if ru else key, row["qty"] if row["qty"] is not None else "—",
              row["generations"], row["reads"], labels[status] if ru else status, sep=" | ")
    print("Эталон для оценки" if ru else "Reference for grading", report["expected"])
    print("Все тройки из четырёх записей" if ru else "All triples from four recordings")
    for item in report["triples"]:
        mark = ("единогласно" if ru else "unanimous") if item["unanimous"] else ""
        vote = item["vote"]
        print(item["attempts"], item["quantities"], "→", vote if vote is not None else "—", mark)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    choices = {",".join(map(str, ids)): ids for ids in TRIPLES}
    parser.add_argument("--attempts", choices=choices, default="1,2,3")
    parser.add_argument("--missing-shipped", action="store_true")
    parser.add_argument("--lang", choices=("ru", "en"), default="ru")
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--json", action="store_true")
    output.add_argument("--bundle", action="store_true")
    args = parser.parse_args()
    if args.bundle:
        print(json.dumps([compare(ids, missing) for ids in TRIPLES for missing in (False, True)]))
        return
    report = compare(choices[args.attempts], args.missing_shipped)
    if args.json:
        print(json.dumps(report))
    else:
        show(report, args.lang)


if __name__ == "__main__":
    main()
