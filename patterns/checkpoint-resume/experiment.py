"""Контрольная точка и внешний журнал при возобновлении записи в каталог."""

import argparse
import json
from copy import deepcopy
from pathlib import Path


DEFAULT_DATA = Path(__file__).with_name("cases.json")
MODES = {"repeat": "Повтор шага", "reconcile": "Сверка по журналу"}


def recovery_action(mode, journal_status, trust_empty=False):
    """Решение для незавершённой попытки после потери ответа."""
    if mode == "repeat":
        return "retry"
    if mode != "reconcile":
        raise ValueError(f"Неизвестный режим: {mode}")
    if journal_status == "applied":
        return "confirm"
    if journal_status == "rejected":
        return "retry"
    if journal_status == "conflict":
        return "review"
    if journal_status == "unknown" and trust_empty:
        return "close_unverified"
    return "wait"


def lookup(journal, intent, attempt):
    """Прочитать только видимые квитанции данной операции и попытки."""
    matches = [
        item for item in journal
        if item["operation"] == intent["operation"] and item["attempt"] == attempt
    ]
    if not matches:
        return "unknown", None
    first = matches[0]
    if first["payload"] != intent["payload"] or any(item != first for item in matches):
        return "conflict", None
    if first["status"] == "applied" and first["row"]:
        return "applied", first["row"]
    if first["status"] == "rejected" and first["row"] is None:
        return "rejected", None
    return "conflict", None


class Catalog:
    """Учебная внешняя система. Каждая успешная отправка добавляет строку."""

    def __init__(self):
        self.rows = []
        self.pending_receipts = []
        self.journal = []

    def apply(self, intent, attempt):
        # Строка и квитанция независимо фиксируют параметры на момент записи.
        row = {**deepcopy(intent), "attempt": attempt, "row": f"K{len(self.rows) + 1}"}
        self.rows.append(row)
        self.pending_receipts.append({**deepcopy(row), "status": "applied"})
        return row["row"]

    def reject(self, intent, attempt):
        self.pending_receipts.append(
            {**deepcopy(intent), "attempt": attempt, "row": None, "status": "rejected"}
        )

    def publish(self):
        self.journal.extend(deepcopy(self.pending_receipts))
        self.pending_receipts.clear()


class Run:
    def __init__(self, intent, mode, trust_empty):
        self.catalog = Catalog()
        # Эта контрольная точка существует ещё до первой отправки.
        self.local = {"intent": deepcopy(intent), "attempt": "A1", "phase": "pending", "receipt": None}
        self.goal = deepcopy(intent)  # Исходное поручение доступно только проверяющему.
        self.ack = None  # Ответ в памяти процесса, исчезает при сбое.
        self.sent = None
        self.mode = mode
        self.trust_empty = trust_empty

    def send(self, intent, attempt):
        self.sent = (deepcopy(intent), attempt)
        self.ack = self.catalog.apply(*self.sent)

    def checkpoint(self):
        if self.ack is None:
            return self.local["phase"]
        receipt, sent = self.ack, self.sent
        self.ack = self.sent = None
        if sent != (self.local["intent"], self.local["attempt"]):
            self.local.update(phase="review", receipt=None)
            return "review"
        self.local.update(phase="done", receipt=receipt)
        return "checkpointed"

    def resume(self):
        if self.local["phase"] == "review":
            return "review"
        if self.local["phase"] == "done" or self.ack is not None:
            return self.checkpoint()
        intent = self.local["intent"]
        attempt = self.local["attempt"]
        status, receipt = "unknown", None
        if self.mode == "reconcile":
            status, receipt = lookup(self.catalog.journal, intent, attempt)
        action = recovery_action(self.mode, status, self.trust_empty)
        if action == "retry":
            self.local["attempt"] = f"A{int(attempt[1:]) + 1}"
            self.send(intent, self.local["attempt"])
        elif action == "confirm":
            self.local.update(phase="done", receipt=receipt)
        elif action == "review":
            self.local["phase"] = "review"
        elif action == "close_unverified":
            self.local.update(phase="done", receipt=None)
        return action

    def advance(self, event, foreign):
        intent, attempt = self.local["intent"], self.local["attempt"]
        if event == "commit":
            self.send(intent, attempt)
            return "accepted"
        if event == "reject":
            self.catalog.reject(intent, attempt)
            return "rejected"
        if event == "drop":
            return "dropped"
        if event == "foreign":
            self.catalog.apply(foreign, "A1")
            return "foreign"
        if event == "crash":
            self.ack = self.sent = None
            return "crashed"
        if event == "publish":
            self.catalog.publish()
            return "published"
        if event == "resume":
            return self.resume()
        if event == "checkpoint":
            return self.checkpoint()
        raise ValueError(f"Неизвестное событие: {event}")

    def snapshot(self, step, event, decision):
        # Каталог открывается проверяющему. Выбор в resume() его не читает.
        intent = self.goal
        rows = sum(
            row["operation"] == intent["operation"] and row["payload"] == intent["payload"]
            for row in self.catalog.rows
        )
        return {
            "step": step, "event": event, "decision": decision,
            "phase": self.local["phase"], "attempt": self.local["attempt"],
            "receipt": self.local["receipt"], "ack": self.ack,
            "catalog": deepcopy(self.catalog.rows), "journal": deepcopy(self.catalog.journal),
            "rows": rows, "duplicates": max(rows - 1, 0), "missing": int(rows == 0),
            "silent_missing": int(rows == 0 and self.local["phase"] == "done"),
        }


def compare(data, case_id=None, step=None, trust_empty=False):
    if step is not None and step < 0:
        raise ValueError("Число шагов должно быть неотрицательным.")
    runs = []
    for case in data["scenarios"]:
        if case_id is not None and case["id"] != case_id:
            continue
        for mode in MODES:
            run = Run(data["intent"], mode, trust_empty)
            trace = [run.snapshot(0, "start", "start")]
            for index, event in enumerate(case["steps"][:step], start=1):
                decision = run.advance(event, data["foreign"])
                trace.append(run.snapshot(index, event, decision))
            runs.append({"case": case["id"], "mode": mode, "trace": trace})
    if not runs:
        raise ValueError(f"Сценарий не найден: {case_id}")
    return {"runs": runs}


DECISIONS = {
    "start": "намерение сохранено", "accepted": "каталог записал строку",
    "rejected": "каталог отклонил попытку окончательно", "dropped": "запрос потерян",
    "foreign": "другая операция записала строку", "crashed": "процесс потерял ответ",
    "published": "квитанции стали видны", "checkpointed": "ответ сохранён на диске",
    "pending": "локальная отметка остаётся открытой", "done": "шаг уже закрыт",
    "retry": "отправлена новая попытка", "confirm": "шаг закрыт по квитанции",
    "review": "параметры расходятся, нужна ручная сверка",
    "wait": "ожидаем сведений", "close_unverified": "шаг закрыт без квитанции",
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", metavar="ID", help="показать ход одного сценария")
    parser.add_argument("--step", type=int, help="исполнить только первые N событий")
    parser.add_argument("--trust-empty", action="store_true",
                        help="ошибочный вариант сверки: закрывать шаг при отсутствии квитанции")
    parser.add_argument("--json", action="store_true", help="полный протокол в JSON")
    parser.add_argument("--data", type=Path, default=DEFAULT_DATA, help="файл сценариев")
    args = parser.parse_args()
    try:
        data = json.loads(args.data.read_text(encoding="utf-8"))
        report = compare(data, args.case, args.step, args.trust_empty)
    except (OSError, KeyError, ValueError) as error:
        parser.error(str(error))
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return
    if args.trust_empty:
        print("Включён ошибочный вариант сверки: закрывать шаг при пустом результате.")
    titles = {case["id"]: case["title"] for case in data["scenarios"]}
    for run in report["runs"]:
        print(f"\n{run['case']} · {titles[run['case']]} · {MODES[run['mode']]}")
        if args.case:
            for item in run["trace"]:
                print(f"  {item['step']}. {DECISIONS[item['decision']]} ({item['attempt']})")
        end = run["trace"][-1]
        print(f"  Строк операции: {end['rows']}, дублей: {end['duplicates']}, "
              f"недостаёт: {end['missing']}, скрытых пропусков: {end['silent_missing']}.")
        print(f"  Контрольная точка: {end['phase']}, квитанция: {end['receipt'] or '—'}.")


if __name__ == "__main__":
    main()
