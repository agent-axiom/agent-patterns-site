"""Как представление переписки меняет решение по заказу. Python 3.12+, без сети."""

import argparse
import json
import re
from pathlib import Path

DEFAULT_DATA = Path(__file__).with_name("data.json")
GENERAL = "Общее решение — заменить все позиции."
ACTION = {"keep": "оставить без замены", "replace": "заменить", "unknown": "неизвестно"}
MODES = {
    "full": "Полная история",
    "summary": "Краткая сводка",
    "select": "Отбор фрагментов",
}
ITEM_DECISION = re.compile(
    r"(?<![\w-])([\w]+(?:-[\w]+)+) — (оставить без замены|заменить)\."
)


def decision(message, item_ids):
    """Распознать одну явную команду клиента из учебного словаря."""
    if message["role"] != "клиент":
        return None
    text = message["text"]
    if GENERAL in text:
        return ("*", "replace")
    match = ITEM_DECISION.search(text)
    if match is None or match[1] not in item_ids:
        return None
    return (match[1], "keep" if match[2] == ACTION["keep"] else "replace")


def latest(history, item_ids):
    """Последняя команда по каждому ключу. Общую команду храним под ключом *."""
    commands = {}
    for message in history:
        parsed = decision(message, item_ids)
        if parsed is not None:
            sku, action = parsed
            commands[sku] = (action, message["id"])
    return commands


def compact(history, item_ids, slots):
    commands = latest(history, item_ids)
    by_source = {source: (sku, action) for sku, (action, source) in commands.items()}
    individuals = [
        msg["id"]
        for msg in history
        if msg["id"] in by_source and by_source[msg["id"]][0] != "*"
    ]
    chosen = set(individuals[-slots:])
    if "*" in commands:
        chosen.add(commands["*"][1])
    summary = []
    for msg in history:
        if msg["id"] in chosen:
            sku, action = by_source[msg["id"]]
            text = GENERAL if sku == "*" else f"{sku} — {ACTION[action]}."
            summary.append({**msg, "text": text})
    return summary


def select_fragments(history, terms, slots):
    """Вернуть исходные фрагменты, используя только видимые слова и роль."""
    terms = set(terms)
    base = None
    ranked = []
    for position, msg in enumerate(history):
        if msg["role"] != "клиент":
            continue
        if GENERAL in msg["text"]:
            base = msg["id"]
            continue
        words = re.findall(r"[а-яёa-z0-9]+", msg["text"].lower())
        overlap = len(terms.intersection(words))
        if overlap:
            ranked.append((overlap, position, msg["id"]))
    chosen = {source for _, _, source in sorted(ranked, reverse=True)[:slots]}
    if base is not None:
        chosen.add(base)
    return [msg for msg in history if msg["id"] in chosen]


def recheck(history, context, sku):
    """Отдельное чтение всех реплик клиента, где буквально указан артикул."""
    if sku is None:
        return context, []
    mentions = re.compile(rf"(?<![\w-]){re.escape(sku)}(?![\w-])", re.IGNORECASE)
    checked = [
        msg
        for msg in history
        if msg["role"] == "клиент" and mentions.search(msg["text"])
    ]
    selected = {msg["id"]: msg for msg in context}
    selected.update((msg["id"], msg) for msg in checked)
    merged = [selected[msg["id"]] for msg in history if msg["id"] in selected]
    return merged, [msg["id"] for msg in checked]


def read_context(context, item_ids):
    commands = latest(context, item_ids)
    default = commands.get("*", ("unknown", None))
    decisions, basis = {}, {}
    for sku in item_ids:
        decisions[sku], basis[sku] = commands.get(sku, default)
    return decisions, basis


def chars(context):
    return len("\n".join(msg["text"] for msg in context))


def score(run, expected, item_ids):
    visible = {msg["id"]: decision(msg, item_ids) for msg in run["context"]}
    correct = {
        sku for sku in item_ids if run["decisions"][sku] == expected["decisions"][sku]
    }
    grounded = {sku for sku in correct if run["basis"][sku] == expected["basis"][sku]}
    exceptions = {sku for sku in item_ids if expected["decisions"][sku] == "keep"}
    return {
        "correct": len(correct),
        "total": len(item_ids),
        "basis_correct": len(grounded),
        "exceptions_total": len(exceptions),
        "exceptions_present": sum(
            visible.get(expected["basis"][sku]) == (sku, "keep") for sku in exceptions
        ),
        "exceptions_kept": len(correct & exceptions),
        "exceptions_grounded": len(grounded & exceptions),
    }


def history_for(data, scenario):
    originals = {msg["id"]: msg for msg in data["messages"]}
    return [originals[source] for source in scenario["order"]]


def compare(data, case_id=None, slots=1, check=None):
    item_ids = [item["id"] for item in data["items"]]
    if not 1 <= slots <= 3:
        raise ValueError("Размер компактного контекста должен быть от 1 до 3 записей.")
    if check is not None and check not in item_ids:
        raise ValueError(f"В заказе нет артикула {check}.")
    results = []
    for scenario in data["scenarios"]:
        if case_id is not None and case_id != scenario["id"]:
            continue
        history = history_for(data, scenario)
        contexts = {
            "full": history,
            "summary": compact(history, item_ids, slots),
            "select": select_fragments(history, data["terms"], slots),
        }
        case = {"id": scenario["id"]}
        for mode, initial in contexts.items():
            context, checked = recheck(history, initial, check)
            decisions, basis = read_context(context, item_ids)
            run = {
                "initial": initial,
                "context": context,
                "checked": checked,
                "initial_chars": chars(initial),
                "chars": chars(context),
                "decisions": decisions,
                "basis": basis,
            }
            run["score"] = score(run, scenario["expected"], item_ids)
            case[mode] = run
        results.append(case)
    if case_id is not None and not results:
        raise ValueError(f"В корпусе нет сценария {case_id}.")
    return {"slots": slots, "check": check, "results": results}


def render_messages(messages):
    return "\n".join(f"[{msg['id']}] {msg['role']}: {msg['text']}" for msg in messages)


def prompt(data, context):
    items = ", ".join(f"{item['id']} ({item['name']})" for item in data["items"])
    return (
        f"Позиции заказа: {items}.\n\n"
        f"{render_messages(context)}\n\n"
        f"{data['question']}\n"
        "Для каждой позиции укажи решение и идентификатор реплики клиента. "
        "Используй только показанный материал. Если решение неизвестно, так и напиши."
    )


def print_report(report, detailed):
    for case in report["results"]:
        print(f"\n{case['id']}")
        for mode, title in MODES.items():
            run = case[mode]
            counts = run["score"]
            print(
                f"  {title}. Символов {run['initial_chars']} → {run['chars']}. "
                f"Повторных чтений {len(run['checked'])}."
            )
            print(
                f"    Действия совпали {counts['correct']}/{counts['total']}. "
                f"Действие и последняя реплика-основание совпали "
                f"{counts['basis_correct']}/{counts['total']}."
            )
            if counts["exceptions_total"]:
                print(
                    f"    Действующих исключений {counts['exceptions_total']}, "
                    f"видны в контексте {counts['exceptions_present']}, "
                    f"применены {counts['exceptions_kept']}, "
                    f"подтверждены нужной репликой {counts['exceptions_grounded']}."
                )
            else:
                print("    Действующих исключений в исходной переписке нет.")
            if detailed:
                print(
                    "    Первичный контекст:",
                    ", ".join(msg["id"] for msg in run["initial"]),
                )
                if report["check"] is not None:
                    print(
                        "    Прочитаны для сверки:",
                        ", ".join(run["checked"]) or "нет реплик",
                    )
                for sku, action in run["decisions"].items():
                    print(
                        f"    {sku}: {ACTION[action]} [{run['basis'][sku] or 'нет основания'}]"
                    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    view = parser.add_mutually_exclusive_group()
    view.add_argument("--case", metavar="ID", help="сравнение для одного сценария")
    view.add_argument("--history", metavar="ID", help="вся исходная переписка сценария")
    view.add_argument(
        "--prompt", metavar="ID", help="вопрос с видимым контекстом для модели"
    )
    parser.add_argument(
        "--mode", choices=MODES, default="full", help="представление для --prompt"
    )
    parser.add_argument(
        "--slots",
        type=int,
        choices=range(1, 4),
        default=1,
        help="места для записей помимо общего решения (по умолчанию 1)",
    )
    parser.add_argument(
        "--check", metavar="SKU", help="перечитать реплики клиента об этом артикуле"
    )
    parser.add_argument("--data", type=Path, default=DEFAULT_DATA)
    parser.add_argument("--json", action="store_true", help="машинно-читаемый вывод")
    args = parser.parse_args()
    try:
        data = json.loads(args.data.read_text(encoding="utf-8"))
        if args.history:
            scenario = next(
                (s for s in data["scenarios"] if s["id"] == args.history), None
            )
            if scenario is None:
                raise ValueError(f"В корпусе нет сценария {args.history}.")
            result = history_for(data, scenario)
            if not args.json:
                print(render_messages(result))
                return
        else:
            result = compare(data, args.prompt or args.case, args.slots, args.check)
            if args.prompt:
                result = prompt(data, result["results"][0][args.mode]["context"])
                if not args.json:
                    print(result)
                    return
            elif not args.json:
                print_report(result, bool(args.case))
                return
        print(json.dumps(result, indent=2, ensure_ascii=False))
    except (OSError, KeyError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
