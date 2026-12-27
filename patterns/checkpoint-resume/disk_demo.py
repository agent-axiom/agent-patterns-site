"""Два файла SQLite сохраняют контрольную точку и состояние учебного каталога.

Каждую команду запускают отдельным процессом. start завершается с кодом 75
после фиксации записи в каталоге, до сохранения квитанции у исполнителя.
"""

import argparse
import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path

from experiment import recovery_action


def connect(directory, name, mode):
    uri = (directory / name).resolve().as_uri() + "?mode=" + mode
    return sqlite3.connect(uri, uri=True)


def append_to_catalog(service, operation, attempt, payload):
    """Каждый принятый запрос добавляет новую строку и квитанцию за одну транзакцию."""
    with service:
        row_id = service.execute(
            "INSERT INTO catalog(operation, attempt, payload) VALUES (?, ?, ?)",
            (operation, attempt, payload),
        ).lastrowid
        service.execute(
            "INSERT INTO journal VALUES (?, ?, ?, ?, 0)",
            (operation, attempt, payload, row_id),
        )
    return row_id


def start(directory):
    intent = json.loads(
        Path(__file__).with_name("cases.json").read_text(encoding="utf-8")
    )["intent"]
    operation = intent["operation"]
    payload = json.dumps(intent["payload"], ensure_ascii=False, sort_keys=True)
    directory.mkdir(exist_ok=False)
    with closing(connect(directory, "worker.sqlite", "rwc")) as worker:
        worker.execute(
            "CREATE TABLE checkpoint (operation TEXT PRIMARY KEY, attempt INTEGER, "
            "payload TEXT, phase TEXT, confirmed_row INTEGER)"
        )
        with worker:
            worker.execute(
                "INSERT INTO checkpoint VALUES (?, 1, ?, 'pending', NULL)",
                (operation, payload),
            )
    with closing(connect(directory, "catalog.sqlite", "rwc")) as service:
        service.executescript(
            "CREATE TABLE catalog (row_id INTEGER PRIMARY KEY, operation TEXT, attempt INTEGER, payload TEXT);"
            "CREATE TABLE journal (operation TEXT, attempt INTEGER, payload TEXT, row_id INTEGER, visible INTEGER);"
        )
        row_id = append_to_catalog(service, operation, 1, payload)
        print(
            f"Каталог зафиксировал K{row_id}. Завершаем процесс до локальной отметки.",
            flush=True,
        )
        os._exit(75)


def visible_receipt(service, operation, attempt, payload):
    rows = service.execute(
        "SELECT DISTINCT payload, row_id FROM journal WHERE visible = 1 AND operation = ? AND attempt = ?",
        (operation, attempt),
    ).fetchall()
    if not rows:
        return "unknown", None
    if len(rows) == 1:
        recorded_payload, row_id = rows[0]
        if recorded_payload == payload and isinstance(row_id, int) and row_id > 0:
            return "applied", row_id
    return "conflict", None


def read_checkpoint(worker):
    return worker.execute(
        "SELECT operation, attempt, payload, phase, confirmed_row FROM checkpoint"
    ).fetchone()


def update_checkpoint(worker, sql, args):
    with worker:
        if worker.execute(sql, args).rowcount != 1:
            raise ValueError("Контрольная точка изменилась. Запустите resume ещё раз.")


def resume(directory, mode):
    with closing(connect(directory, "worker.sqlite", "rw")) as worker:
        operation, attempt, payload, phase, confirmed_row = read_checkpoint(worker)
        if phase == "review":
            print("Расхождение уже передано на ручную сверку.")
            return
        if phase == "done":
            print(f"Шаг уже закрыт квитанцией K{confirmed_row}.")
            return
        with closing(connect(directory, "catalog.sqlite", "rw")) as service:
            status, row_id = ("unknown", None)
            if mode == "reconcile":
                status, row_id = visible_receipt(service, operation, attempt, payload)
            action = recovery_action(mode, status)
            if action == "wait":
                print(
                    f"Для {operation}/A{attempt} нет однозначной квитанции. Шаг остаётся открытым."
                )
                return
            if action == "review":
                update_checkpoint(
                    worker,
                    "UPDATE checkpoint SET phase = 'review' "
                    "WHERE operation = ? AND attempt = ? AND phase = 'pending' AND payload = ?",
                    (operation, attempt, payload),
                )
                print(f"Конфликт по {operation}/A{attempt}. Нужна ручная сверка.")
                return
            if action == "retry":
                update_checkpoint(
                    worker,
                    "UPDATE checkpoint SET attempt = attempt + 1 WHERE operation = ? AND attempt = ? AND phase = 'pending'",
                    (operation, attempt),
                )
                attempt += 1
                row_id = append_to_catalog(service, operation, attempt, payload)
                print(f"Каталог принял повтор {operation}/A{attempt}.")
            elif action != "confirm":
                raise ValueError(f"Неизвестный исход восстановления: {action}")
            update_checkpoint(
                worker,
                "UPDATE checkpoint SET phase = 'done', confirmed_row = ? "
                "WHERE operation = ? AND attempt = ? AND phase = 'pending'",
                (row_id, operation, attempt),
            )
            print(f"Шаг закрыт квитанцией K{row_id}.")


def publish(directory):
    with closing(connect(directory, "catalog.sqlite", "rw")) as service:
        with service:
            count = service.execute(
                "UPDATE journal SET visible = 1 WHERE visible = 0"
            ).rowcount
    print(f"Новых квитанций в доступном для чтения журнале: {count}.")


def status(directory):
    with closing(connect(directory, "worker.sqlite", "ro")) as worker:
        operation, attempt, payload, phase, confirmed_row = read_checkpoint(worker)
    with closing(connect(directory, "catalog.sqlite", "ro")) as service:
        catalog = service.execute(
            "SELECT row_id FROM catalog WHERE operation = ? AND payload = ? ORDER BY row_id",
            (operation, payload),
        ).fetchall()
        receipts = service.execute(
            "SELECT attempt, row_id FROM journal WHERE visible = 1 AND operation = ? ORDER BY row_id",
            (operation,),
        ).fetchall()
    result = {
        "operation": operation,
        "attempt": f"A{attempt}",
        "phase": phase,
        "confirmed_row": f"K{confirmed_row}" if confirmed_row is not None else None,
        "visible_journal": [f"A{number} → K{row}" for number, row in receipts],
        "catalog_rows": [f"K{row}" for (row,) in catalog],
        "duplicates": max(0, len(catalog) - 1),
        "missing": int(not catalog),
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("start", "status", "publish", "resume"):
        command = commands.add_parser(name)
        command.add_argument(
            "directory", type=Path, help="каталог опыта (для start — новый)"
        )
        if name == "resume":
            command.add_argument(
                "--mode", required=True, choices=["repeat", "reconcile"]
            )
    args = parser.parse_args()
    try:
        if args.command == "resume":
            resume(args.directory, args.mode)
        else:
            {"start": start, "publish": publish, "status": status}[args.command](
                args.directory
            )
    except FileExistsError:
        parser.exit(
            2,
            f"Каталог {args.directory} уже существует. Для нового опыта укажите другой путь.\n",
        )
    except (OSError, sqlite3.Error, ValueError) as error:
        parser.exit(2, f"Ошибка: {error}\n")


if __name__ == "__main__":
    main()
