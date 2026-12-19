"""Practice allocating two optional calls. All outcomes are synthetic and offline."""

import argparse

from experiment import read
from queue_budget import Request, avoided_loss, command, evaluate
from stream_budget import choose, decide

# Counts per ten previous pairs. No answers are available at routing time.
SHIFT = [
    Request("S1", 4, 1, 2),
    Request("S2", 5, 1, 4),
    Request("S3", 5, 2, 8),
    Request("S4", 6, 1, 9),
    Request("S5", 2, 3, 3),
]
BUDGET = 15


def number(value, places, ru):
    text = f"{float(value):.{places}f}"
    return text.replace(".", ",") if ru else text


def code(picks):
    return "".join("1" if item in picks else "0" for item in SHIFT)


def ask(prompt, choices):
    while True:
        answer = input(prompt).strip()
        if answer in choices:
            return answer


def play(items, slots, ru):
    prompt = "1 — сразу, 2 — резерв" if ru else "1 immediate, 2 reserve"
    rule = ask(prompt + " [1/2] ", ("1", "2"))
    release = 1 if rule == "1" else 4
    selected = []
    for pos, item in enumerate(items, 1):
        score = avoided_loss(item)
        call = decide(score, slots, pos, release) == "call"
        default = "1" if call else "0"
        print(
            f"{item.key}  +{item.fixed} / -{item.spoiled}  "
            f"{'цена' if ru else 'loss'}={item.loss}  "
            f"{'оценка' if ru else 'score'}={number(score, 1, ru)}  "
            f"{'осталось вызовов' if ru else 'calls left'}={slots}"
        )
        if not slots:
            continue
        prompt = "0 оставить, 1 повторить" if ru else "0 keep, 1 escalate"
        answer = ask(f"{prompt} [Enter={default}] ", ("0", "1", ""))
        if (answer or default) == "1":
            selected.append(item)
            slots -= 1
    return selected


def describe(row):
    qty = "" if row["qty"] is None else f" {row['qty']}"
    return f"{row['order']} {row['action']}{qty}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lang", choices=("ru", "en"), default="en")
    parser.add_argument("--picks", help="Replay one bit per request, 1 = escalate")
    args = parser.parse_args()
    ru = args.lang == "ru"
    tariffs = read("cases.json")["tariffs"]
    base = len(SHIFT) * tariffs["compact"]
    slots = (BUDGET - base) // tariffs["large"]
    if slots < 0:
        parser.error("Insufficient budget for first reads.")

    if args.picks is None:
        try:
            selected = play(iter(SHIFT), slots, ru)
            print("Ваш код" if ru else "Your code", code(selected))
            input(
                "Оцените ожидаемый выигрыш. Enter для сверки. "
                if ru
                else "Estimate the expected savings. Press Enter to check. "
            )
        except EOFError:
            parser.exit(1, "Смена прервана.\n" if ru else "Shift interrupted.\n")
    else:
        bits = args.picks
        if len(bits) != len(SHIFT) or set(bits) - {"0", "1"} or bits.count("1") > slots:
            parser.error(
                f"Нужно {len(SHIFT)} цифр 0 или 1, максимум {slots} единицы."
                if ru
                else f"Use {len(SHIFT)} binary digits with at most {slots} ones."
            )
        selected = [item for bit, item in zip(bits, SHIFT) if bit == "1"]

    plans = [
        ("без повторов" if ru else "compact", []),
        ("сразу" if ru else "immediate", choose(iter(SHIFT), slots, 1)),
        ("резерв" if ru else "reserve", choose(iter(SHIFT), slots, 4)),
        ("ваш выбор" if ru else "yours", selected),
    ]
    outcomes = read("shift.json")
    print(
        "\nПравило | Код | Верно | Расход | За верный | Потери"
        if ru
        else "\nPolicy | Code | Correct | Spend | Per correct | Loss"
    )
    for name, picks in plans:
        correct, loss, _, _ = evaluate(SHIFT, picks, outcomes)
        cost = base + tariffs["large"] * len(picks)
        unit = number(cost / correct, 2, ru) if correct else "—"
        print(name, code(picks), f"{correct}/{len(SHIFT)}", cost, unit, loss, sep=" | ")

    _, baseline, _, _ = evaluate(SHIFT, [], outcomes)
    _, loss, fixed, spoiled = evaluate(SHIFT, selected, outcomes)
    forecast = number(sum(avoided_loss(item) for item in selected), 1, ru)
    print("Исправлено" if ru else "Fixed", ", ".join(fixed) or "—")
    print("Испорчено" if ru else "Spoiled", ", ".join(spoiled) or "—")
    print(
        "Снижение потерь (прогноз / факт)" if ru else "Loss saved (forecast / actual)",
        forecast,
        "/",
        baseline - loss,
    )
    print(
        "\nПервый ответ -> итог | эталон | потери"
        if ru
        else "\nFirst -> final | reference | loss"
    )
    for item in SHIFT:
        row = outcomes[item.key]
        first = command(row["compact"])
        final = command(row["large"]) if item in selected else first
        expected = command(row["expected"])
        penalty = 0 if final == expected else item.loss
        print(item.key, row[args.lang])
        print(
            f"  {describe(first)} -> {describe(final)} | {describe(expected)} | {penalty}"
        )


if __name__ == "__main__":
    main()
