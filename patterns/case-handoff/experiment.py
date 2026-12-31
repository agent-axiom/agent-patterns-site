"""Спорный счёт: консультация и передача обращения. Python 3.12+, без сети."""

import argparse
import json
from pathlib import Path


DEFAULT_DATA = Path(__file__).with_name("data.json")
MODES = {"consult": "Консультация", "handoff": "Передача обращения"}
ACTORS = {"support": "поддержка", "specialist": "специалист"}
ACTIONS = {
    "request": "Передать пакет специалисту",
    "accept": "Принять работу",
    "amend": "Принять поправку клиента",
    "inspect": "Сверить позицию с актом",
    "decline": "Отклонить запрос",
    "send": "Ответить от имени ответственного",
    "send_support": "Поддержка пытается ответить",
    "send_specialist": "Специалист пытается ответить",
}
STATUSES = {
    "requested": "первоначальный пакет сохранён",
    "accepted": "специалист принял работу и дочитал журнал",
    "routed": "сообщение принято",
    "advised": "заключение передано поддержке",
    "reviewed": "заключение у специалиста",
    "declined": "обращение остаётся у поддержки",
    "sent": "ответ записан в исходящие",
    "wrong_owner": "у отправителя нет права отвечать по обращению",
    "duplicate": "повтор, нового действия нет",
    "no_finding": "заключения пока нет",
    "stale": "заключение составлено по прежней версии обращения",
    "ignored": "переход в этой фазе не выполняется",
}


def check_line(lines, view):
    """Сверить строку из той версии вопроса, которую получил специалист."""
    line = lines[view["line"]]
    excess_units = max(0, line["units_billed"] - line["units_confirmed"])
    return {
        **view,
        "record": line["record"],
        "adjustment": excess_units * line["unit_price"],
    }


class Ticket:
    """События одного обращения обрабатываются последовательно в порядке журнала."""

    def __init__(self, data, mode, snapshot_only=False):
        self.data = data
        self.mode = mode
        self.snapshot_only = snapshot_only
        first = data["initial"]
        self.journal = [{"rev": 1, "line": first["line"], "source": first["id"]}]
        self.inboxes = {"support": list(self.journal), "specialist": []}
        self.owner = "support"
        self.phase = "open"
        self.packet = None
        self.finding = None
        self.correction_recipient = None
        self.outbox = []
        self.trace = []

    def request(self):
        if self.phase != "open":
            return "ignored"
        self.packet = self.journal[-1].copy()
        self.phase = "pending"
        return "requested"

    def accept(self):
        if self.phase != "pending":
            return "ignored"
        # Приёмка и дочитывание журнала — один переход между входными событиями.
        self.inboxes["specialist"] = list(self.journal)
        if self.mode == "handoff":
            self.owner = "specialist"
        self.phase = "accepted"
        return "accepted"

    def amend(self):
        correction = self.data["correction"]
        if any(entry["source"] == correction["id"] for entry in self.journal):
            return "duplicate"
        entry = {
            "rev": self.journal[-1]["rev"] + 1,
            "line": correction["line"],
            "source": correction["id"],
        }
        self.journal.append(entry)
        self.correction_recipient = self.owner
        self.inboxes[self.owner].append(entry)
        if self.phase == "accepted" and self.mode == "consult":
            self.inboxes["specialist"].append(entry)
        return "routed"

    def decline(self):
        if self.phase != "pending":
            return "ignored"
        self.phase = "declined"
        return "declined"

    def inspect(self):
        if self.phase != "accepted":
            return "ignored"
        view = self.packet if self.snapshot_only else self.inboxes["specialist"][-1]
        self.finding = check_line(self.data["lines"], view)
        return "advised" if self.mode == "consult" else "reviewed"

    def send(self, actor):
        if actor != self.owner:
            return "wrong_owner"
        if self.outbox:
            return "duplicate"
        if self.finding is None:
            return "no_finding"
        if self.finding["rev"] != self.journal[-1]["rev"]:
            return "stale"
        self.outbox.append({"actor": actor, **self.finding})
        return "sent"

    def advance(self, action):
        if action == "request":
            actor, status = "support", self.request()
        elif action == "amend":
            actor, status = self.owner, self.amend()
        elif action == "accept":
            actor, status = "specialist", self.accept()
        elif action == "decline":
            actor, status = "specialist", self.decline()
        elif action == "inspect":
            actor, status = "specialist", self.inspect()
        elif action in {"send", "send_support", "send_specialist"}:
            actor = self.owner if action == "send" else action.removeprefix("send_")
            status = self.send(actor)
        else:
            raise ValueError(f"Неизвестный шаг: {action}")
        self.trace.append(
            {
                "step": len(self.trace) + 1,
                "action": action,
                "actor": actor,
                "status": status,
                "owner": self.owner,
                "rev": self.journal[-1]["rev"],
            }
        )

    def report(self):
        return {
            "owner": self.owner,
            "rev": self.journal[-1]["rev"],
            "phase": self.phase,
            "recipient": self.correction_recipient,
            "seen": {
                actor: [msg["source"] for msg in inbox]
                for actor, inbox in self.inboxes.items()
            },
            "packet": self.packet,
            "finding": self.finding,
            "outbox": self.outbox,
            "trace": self.trace,
        }


def score(result, expected, mode):
    """Проверить отправленное клиенту и ответственность после последнего шага."""
    replies = result["outbox"]
    count_ok = len(replies) == expected["count"]

    def matches(fields):
        if not count_ok:
            return False
        return all(
            reply[key] == value for reply in replies for key, value in fields.items()
        )

    owner = expected["owner"][mode]
    return {
        "count_ok": count_ok,
        "line_ok": matches({"line": expected["line"]}),
        "adjustment_ok": matches({"adjustment": expected["adjustment"]}),
        "owner_ok": result["owner"] == owner,
        "recipient_ok": result["recipient"] == expected["recipient"][mode],
        "sender_ok": matches({"actor": owner}),
        "evidence_ok": count_ok and all(
            reply.get("source") == expected["source"]
            and reply.get("record") == expected["record"]
            and type(reply.get("rev")) is int
            and reply["rev"] == expected["rev"]
            for reply in replies
        ),
    }


def compare(data, case_id=None, snapshot_only=False, step=None):
    if step is not None and step < 0:
        raise ValueError("Число шагов должно быть неотрицательным.")
    scenarios = [
        case for case in data["scenarios"] if case_id is None or case["id"] == case_id
    ]
    if case_id is not None and not scenarios:
        raise ValueError(f"Неизвестный сценарий: {case_id}")
    results = []
    for case in scenarios:
        steps = case["steps"][:step]
        complete = len(steps) == len(case["steps"])
        row = {"id": case["id"]}
        for mode in MODES:
            ticket = Ticket(data, mode, snapshot_only)
            for action in steps:
                ticket.advance(action)
            result = ticket.report()
            result["score"] = (
                score(result, case["expected"], mode) if complete else None
            )
            row[mode] = result
        results.append(row)
    return {"snapshot_only": snapshot_only, "step": step, "results": results}


def render(report, data, *, detailed):
    titles = {case["id"]: case["title"] for case in data["scenarios"]}
    print(f"Обращение {data['ticket']} · счёт {data['invoice']}")
    for row in report["results"]:
        print(f"\n{row['id']}. {titles[row['id']]}")
        for mode, name in MODES.items():
            run = row[mode]
            recipient = ACTORS.get(run["recipient"], "поправка пока не получена")
            print(
                f"  {name}. Ответственный — {ACTORS[run['owner']]}. "
                f"Поправка — {recipient}."
            )
            if detailed:
                for event in run["trace"]:
                    print(
                        f"    {event['step']}. {ACTIONS[event['action']]} "
                        f"({ACTORS[event['actor']]}) — {STATUSES[event['status']]}; "
                        f"версия {event['rev']}, ответственный — {ACTORS[event['owner']]}."
                    )
                for actor, sources in run["seen"].items():
                    print(
                        f"    Сообщения клиента ({ACTORS[actor]}): {', '.join(sources) or 'нет'}."
                    )
            print(f"    Ответов клиенту: {len(run['outbox'])}.")
            for reply in run["outbox"]:
                line = data["lines"][reply["line"]]
                print(
                    f"    {ACTORS[reply['actor']].capitalize()}: {line['title']}. "
                    f"Сумма для корректировки — {reply['adjustment']} руб. "
                    f"Основания — {reply['source']}, {reply['record']}; версия {reply['rev']}."
                )
            if run["score"] is None:
                print("    Промежуточный шаг.")
            elif not all(run["score"].values()):
                print("    Итог расходится с ожидаемым.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", metavar="ID", help="сценарий, например H3")
    parser.add_argument("--step", type=int, help="исполнить только первые N шагов")
    parser.add_argument(
        "--snapshot-only",
        action="store_true",
        help="строить заключение только по первоначальному пакету",
    )
    parser.add_argument("--json", action="store_true", help="машинно-читаемый вывод")
    parser.add_argument(
        "--data", type=Path, default=DEFAULT_DATA, help="путь к учебным данным"
    )
    args = parser.parse_args()
    try:
        data = json.loads(args.data.read_text(encoding="utf-8"))
        report = compare(data, args.case, args.snapshot_only, args.step)
    except (OSError, KeyError, ValueError) as error:
        parser.error(str(error))
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        render(report, data, detailed=args.case is not None)


if __name__ == "__main__":
    main()
