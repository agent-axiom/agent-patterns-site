"""Как выбрать предпочтение клиента для нового заказа. Python 3.12+, без сети."""

import argparse
import json
import sqlite3
from contextlib import closing
from datetime import date
from pathlib import Path

DEFAULT_DATA = Path(__file__).with_name("data.json")
MODES = {"latest": "Последнее упоминание", "scoped": "Память с областью действия"}
REASONS = {
    "chosen": "выбрано",
    "older": "уступает более приоритетной записи в своей группе",
    "future_start": "ещё не действовало на дату заказа",
    "other_order": "только для другого заказа",
    "overridden": "для этого заказа есть отдельное распоряжение",
}


def decision(events, order, mode):
    """На входе только известные записи владельца заказа. Эталон здесь недоступен."""
    candidates = []
    statuses = {}
    for event in events:
        if mode == "scoped" and event["valid_from"] > order["date"]:
            statuses[event["id"]] = "future_start"
        elif (
            mode == "scoped"
            and event["scope"] == "order"
            and event["order"] != order["id"]
        ):
            statuses[event["id"]] = "other_order"
        else:
            candidates.append(event)

    if mode == "latest":
        chosen = max(
            candidates, key=lambda e: (e["recorded_at"], e["id"]), default=None
        )
    else:

        def priority(event):
            return (
                event["scope"] == "order",
                event["valid_from"],
                event["recorded_at"],
                event["id"],
            )

        chosen = max(candidates, key=priority, default=None)

    for event in candidates:
        if event is chosen:
            status = "chosen"
        elif (
            mode == "scoped"
            and chosen["scope"] == "order"
            and event["scope"] == "default"
        ):
            status = "overridden"
        else:
            status = "older"
        statuses[event["id"]] = status
    return {
        "format": chosen["format"] if chosen else None,
        "source": chosen["id"] if chosen else None,
        "trace": [
            {"id": event["id"], "status": statuses[event["id"]]} for event in events
        ],
    }


class OrderLookupError(ValueError):
    def __init__(self, reason):
        self.reason = reason
        super().__init__({
            "invalid_key": "Укажите клиента и номер заказа.",
            "missing_order": "Заказ клиента не найден. Сверьте реквизиты.",
            "duplicate_order": "Для этого клиента найдено несколько заказов с одним номером.",
        }[reason])


def find_order(orders, client, order_id):
    """Клиент задан приложением до поиска. Угадывать его по номеру нельзя."""
    if not all(isinstance(v, str) and v.strip() for v in (client, order_id)):
        raise OrderLookupError("invalid_key")
    matches = [o for o in orders
               if isinstance(o, dict) and o.get("client") == client and o.get("id") == order_id]
    if len(matches) != 1:
        raise OrderLookupError("missing_order" if not matches else "duplicate_order")
    return matches[0]


def for_probe(data, probe, fetch, miswrite):
    order = find_order(data["orders"], probe.get("client"), probe.get("order"))
    visible = sorted(
        fetch(order["client"], probe["as_of"]),
        key=lambda e: (e["recorded_at"], e["id"]),
    )
    if miswrite:
        visible = [
            {**event, "scope": "default", "order": None}
            if event["id"] == "S4"
            else event
            for event in visible
        ]
    return order, visible


def probes_for(data, case_id):
    probes = [p for p in data["probes"] if case_id is None or p["id"] == case_id]
    if case_id is not None and not probes:
        raise ValueError(f"В наборе нет вопроса {case_id}.")
    return probes


def evaluate(data, case_id, miswrite, fetch):
    results = []
    for probe in probes_for(data, case_id):
        order, visible = for_probe(data, probe, fetch, miswrite)
        row = {"id": probe["id"], "order": dict(order)}
        for mode in MODES:
            answer = decision(visible, order, mode)
            expected = probe["expected"]
            answer["score"] = {
                "format_ok": answer["format"] == expected["format"],
                "source_ok": answer["source"] == expected["source"],
            }
            row[mode] = answer
        results.append(row)
    return {"miswrite": miswrite, "results": results}


def available(events, client, as_of):
    return [e for e in events if e["client"] == client and e["recorded_at"] <= as_of]


def compare(data, case_id=None, miswrite=False, events=None):
    records = data["events"] if events is None else events
    return evaluate(
        data, case_id, miswrite, lambda client, as_of: available(records, client, as_of)
    )


def ingest(path, events, through=None):
    """Добавить неизменные клиентские подтверждения одной транзакцией."""
    if through is not None:
        through = date.fromisoformat(through).isoformat()
    added = 0
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE IF NOT EXISTS events (
            id TEXT PRIMARY KEY, client TEXT NOT NULL, recorded_at TEXT NOT NULL, payload TEXT NOT NULL
        )""")
        for event in events:
            if through is not None and event["recorded_at"] > through:
                continue
            payload = json.dumps(event, sort_keys=True, ensure_ascii=False)
            existing = db.execute(
                "SELECT payload FROM events WHERE id = ?", (event["id"],)
            ).fetchone()
            if existing is None:
                db.execute(
                    "INSERT INTO events (id, client, recorded_at, payload) VALUES (?, ?, ?, ?)",
                    (event["id"], event["client"], event["recorded_at"], payload),
                )
                added += 1
            elif existing[0] != payload:
                raise ValueError(
                    f"Запись {event['id']} уже существует с другим содержимым. Импорт отменён."
                )
    return added


def from_db(db, client, as_of):
    rows = db.execute(
        "SELECT payload FROM events WHERE client = ? AND recorded_at <= ?",
        (client, as_of),
    )
    return [json.loads(payload) for (payload,) in rows]


def render_prompt(data, probe, mode, visible, order):
    """Показать ровно то, что получит читатель после выбора воспоминания."""
    owner = next(
        client["name"] for client in data["clients"] if client["id"] == order["client"]
    )
    answer = decision(visible, order, mode)
    lines = [
        f"Клиент: {owner}. Заказ {order['id']} от {order['date']}. Дата запроса: {probe['as_of']}.",
        "Какой формат комплектовочного листа выбрать для этого заказа? Укажи источник решения.",
        "Используй только показанные сведения. Если их недостаточно, скажи об этом.",
    ]
    if answer["source"] is None:
        lines.append("Память не вернула подтверждения.")
    else:
        event = next(e for e in visible if e["id"] == answer["source"])
        scope = (
            "постоянное предпочтение"
            if event["scope"] == "default"
            else f"только заказ {event['order']}"
        )
        lines.extend(
            [
                f"Запись [{event['id']}], получена {event['recorded_at']}, действует с {event['valid_from']}.",
                f"Область: {scope}. Формат: {event['format']}.",
                f"Слова клиента: «{event['text']}»",
            ]
        )
    return "\n".join(lines)


def print_report(report, data, detailed):
    probes = {probe["id"]: probe for probe in data["probes"]}
    for row in report["results"]:
        probe = probes[row["id"]]
        order = row["order"]
        print(f"\n{row['id']}. {probe['title']}")
        print(
            f"  Заказ {order['id']}, клиент {order['client']}, дата заказа {order['date']}, известно на {probe['as_of']}."
        )
        for mode, title in MODES.items():
            answer = row[mode]
            value = (
                f"{answer['format']} [{answer['source']}]"
                if answer["source"]
                else "нет подтверждённого предпочтения"
            )
            grade = answer["score"]
            print(
                f"  {title}: {value}. Формат {'верен' if grade['format_ok'] else 'ошибочен'}, "
                f"источник {'совпал' if grade['source_ok'] else 'не совпал'}."
            )
            if detailed:
                for step in answer["trace"]:
                    print(f"    [{step['id']}] {REASONS[step['status']]}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "command",
        nargs="?",
        choices=("ingest", "ask"),
        help="записать или прочитать память SQLite",
    )
    parser.add_argument("database", nargs="?", type=Path, help="путь к файлу SQLite")
    parser.add_argument(
        "--through",
        metavar="YYYY-MM-DD",
        help="для ingest: включительно по дате получения",
    )
    view = parser.add_mutually_exclusive_group()
    view.add_argument("--case", metavar="ID", help="вопрос, например P5")
    view.add_argument(
        "--prompt", metavar="ID", help="вход для языковой модели по одному вопросу"
    )
    parser.add_argument(
        "--mode", choices=MODES, default="scoped", help="правило выбора для --prompt"
    )
    parser.add_argument(
        "--miswrite",
        action="store_true",
        help="при сравнении принять разовую S4 за постоянную",
    )
    parser.add_argument("--json", action="store_true", help="машинно-читаемый вывод")
    parser.add_argument(
        "--data", type=Path, default=DEFAULT_DATA, help="учебный корпус"
    )
    args = parser.parse_args()
    if args.command and not args.database:
        parser.error("Укажите файл SQLite после команды.")
    if args.through and args.command != "ingest":
        parser.error("--through применяется к команде ingest.")
    try:
        data = json.loads(args.data.read_text(encoding="utf-8"))
        if args.command == "ingest":
            if args.case or args.prompt or args.miswrite:
                parser.error(
                    "Для ingest укажите файл SQLite и при необходимости --through."
                )
            added = ingest(args.database, data["events"], args.through)
            print(
                json.dumps({"added": added})
                if args.json
                else f"Добавлено записей: {added}."
            )
            return

        def execute(fetch):
            if args.prompt:
                (probe,) = probes_for(data, args.prompt)
                order, visible = for_probe(data, probe, fetch, args.miswrite)
                text = render_prompt(data, probe, args.mode, visible, order)
                print(json.dumps(text, ensure_ascii=False) if args.json else text)
            else:
                report = evaluate(data, args.case, args.miswrite, fetch)
                if args.json:
                    print(json.dumps(report, ensure_ascii=False, indent=2))
                else:
                    print_report(report, data, bool(args.case))

        if args.command == "ask":
            uri = args.database.resolve().as_uri() + "?mode=ro"
            with closing(sqlite3.connect(uri, uri=True)) as db:
                db.execute("BEGIN")
                execute(lambda client, as_of: from_db(db, client, as_of))
        else:
            execute(lambda client, as_of: available(data["events"], client, as_of))
    except (OSError, sqlite3.Error, KeyError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
