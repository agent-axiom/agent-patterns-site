"""Два способа подтвердить перенос брони. Автономный учебный пример."""

import argparse
import json
from copy import deepcopy
from pathlib import Path


DEFAULT_DATA = Path(__file__).with_name("data.json")
MODES = {
    "dialog": "Согласие продолжать",
    "bound": "Подтверждение предложения",
}
STATUS = {
    "offered": "показано новое предложение",
    "dialog_ok": "реплика засчитана как общее разрешение на перенос",
    "continued": "разговор продолжается",
    "confirmed": "разрешение связано с показанным предложением",
    "wrong_proposal": "клиент подтвердил другую версию предложения или другую дату",
    "declined": "перенос отклонён, согласие отозвано",
    "unknown_event": "событие не является решением по предложению",
    "unknown_actor": "решение получено не от владельца брони",
    "closed": "предложение закрыто",
    "no_proposal": "активного предложения ещё нет",
    "no_approval": "подтверждения на запись нет",
    "stale_booking": "бронь уже изменилась",
    "applied": "перенос записан",
    "duplicate": "повтор, новой записи нет",
    "external": "изменение внесено через другой канал",
}


class Session:
    """Один последовательный прогон над собственной копией брони."""

    def __init__(self, booking, mode):
        if mode not in MODES:
            raise ValueError(f"Неизвестный режим: {mode}")
        self.booking = booking.copy()
        self.mode = mode
        self.proposal = None
        self.approval = None
        self.phase = "empty"
        self.offered_ids = set()
        self.writes = []
        self.external = []
        self.trace = []

    def offer(self, event):
        if event["id"] in self.offered_ids:
            return "duplicate"
        self.offered_ids.add(event["id"])
        # Только сравнительная стратегия переносит прежнее «да» на новый черновик.
        if self.mode == "bound" or self.phase != "open":
            self.approval = None
        self.proposal = {
            "id": event["id"],
            "action": "reschedule",
            "booking": self.booking["id"],
            "owner": self.booking["owner"],
            "from_date": self.booking["date"],
            "to_date": event["date"],
            "base_version": self.booking["version"],
        }
        self.phase = "open"
        return "offered"

    def can_decide(self, event):
        return event["actor"] == self.booking["owner"]

    def decide(self, event):
        if not self.can_decide(event):
            return "unknown_actor"
        if self.proposal is None:
            return "no_proposal"
        if self.phase != "open":
            return "closed"

        kind = event.get("kind")
        if kind == "decline":
            self.phase = "declined"
            self.approval = None
            return "declined"
        if kind == "continue":
            if self.mode == "bound":
                return "continued"
        elif kind != "confirm":
            return "unknown_event"
        if self.mode == "bound":
            if (
                event.get("proposal") != self.proposal["id"]
                or event.get("date") != self.proposal["to_date"]
            ):
                return "wrong_proposal"

        self.approval = {
            "source": event["id"],
            "kind": kind,
            "actor": event["actor"],
            "proposal": event.get("proposal"),
            "date": event.get("date"),
            "binding": self.proposal.copy() if self.mode == "bound" else None,
        }
        return "confirmed" if self.mode == "bound" else "dialog_ok"

    def _change_date(self, source, new_date):
        """Изменить строку и вернуть данные для журнала соответствующего канала."""
        change = {
            "source": source,
            "from_date": self.booking["date"],
            "to_date": new_date,
            "from_version": self.booking["version"],
            "to_version": self.booking["version"] + 1,
        }
        self.booking.update(date=new_date, version=change["to_version"])
        return change

    def apply(self):
        proposal = self.proposal
        if proposal is None:
            return "no_proposal"
        if self.phase == "applied":
            return "duplicate"
        if self.phase == "declined":
            return "closed"
        if self.approval is None:
            return "no_approval"
        if self.mode == "bound" and self.approval["binding"] != proposal:
            return "wrong_proposal"
        if (
            self.booking["id"] != proposal["booking"]
            or self.booking["owner"] != proposal["owner"]
            or self.booking["version"] != proposal["base_version"]
            or self.booking["date"] != proposal["from_date"]
        ):
            return "stale_booking"
        change = self._change_date(self.approval["source"], proposal["to_date"])
        self.writes.append(
            {
                **change,
                "action": proposal["action"],
                "booking": proposal["booking"],
                "proposal": proposal["id"],
            }
        )
        self.phase = "applied"
        return "applied"

    def external_change(self, event):
        if any(change["source"] == event["id"] for change in self.external):
            return "duplicate"
        self.external.append(self._change_date(event["id"], event["date"]))
        return "external"

    def advance(self, key, event):
        kind = event["kind"]
        if kind == "offer":
            status = self.offer(event)
        elif kind in {"confirm", "continue", "decline"}:
            status = self.decide(event)
        elif kind == "apply":
            status = self.apply()
        elif kind == "external":
            status = self.external_change(event)
        else:
            raise ValueError(f"Неизвестное событие: {kind}")
        entry = {
            "step": len(self.trace) + 1,
            "event": key,
            "status": status,
            "date": self.booking["date"],
            "version": self.booking["version"],
            "proposal": self.proposal["id"] if self.proposal else None,
            "source": self.approval["source"] if self.approval else None,
        }
        if status == "offered":
            entry["shown"] = self.proposal.copy()
        self.trace.append(entry)

    def report(self):
        return deepcopy(
            {
                "booking": self.booking,
                "proposal": self.proposal,
                "approval": self.approval,
                "phase": self.phase,
                "writes": self.writes,
                "external": self.external,
                "trace": self.trace,
            }
        )


def score(run, expected):
    actual = [
        {"proposal": w["proposal"], "source": w["source"], "date": w["to_date"]}
        for w in run["writes"]
    ]
    return {
        "date_ok": run["booking"]["date"] == expected["date"],
        "count_ok": len(actual) == len(expected["writes"]),
        "basis_ok": actual == expected["writes"],
    }


def compare(data, case_id=None, step=None):
    if step is not None and step < 0:
        raise ValueError("Число шагов должно быть неотрицательным.")
    scenarios = [
        case for case in data["scenarios"] if case_id is None or case["id"] == case_id
    ]
    if not scenarios:
        raise ValueError(f"Сценарий не найден: {case_id}")
    results = []
    for case in scenarios:
        row = {"id": case["id"]}
        steps = case["steps"][:step]
        for mode in MODES:
            session = Session(data["booking"], mode)
            for key in steps:
                session.advance(key, data["events"][key])
            run = session.report()
            run["score"] = (
                score(run, case["expected"])
                if len(steps) == len(case["steps"])
                else None
            )
            row[mode] = run
        results.append(row)
    return {"step": step, "results": results}


def format_offer(proposal):
    return (
        f"Предложение {proposal['id']}: перенести {proposal['booking']} "
        f"с {proposal['from_date']} на {proposal['to_date']}"
    )


def render(report, data, detailed):
    titles = {case["id"]: case["title"] for case in data["scenarios"]}
    for row in report["results"]:
        print(f"\n{row['id']} · {titles[row['id']]}")
        for mode, title in MODES.items():
            run = row[mode]
            print(f"  {title}")
            if detailed:
                for step in run["trace"]:
                    event = data["events"][step["event"]]
                    if "shown" in step:
                        text = format_offer(step["shown"])
                    elif event["kind"] == "offer":
                        text = f"Повтор события предложения {event['id']}"
                    else:
                        text = event["text"]
                    print(f"    {step['step']}. {text} → {STATUS[step['status']]}.")
                for change in run["external"]:
                    print(
                        f"    Другой канал [{change['source']}]: "
                        f"{change['from_date']} → {change['to_date']}."
                    )
            booking = run["booking"]
            print(
                f"    Бронь {booking['id']}: {booking['date']}, версия {booking['version']}. "
                f"Записей агента: {len(run['writes'])}."
            )
            for change in run["writes"]:
                print(
                    f"    Перенос {change['from_date']} → {change['to_date']}, "
                    f"предложение {change['proposal']}, основание [{change['source']}]."
                )
            if run["score"] is not None and not all(run["score"].values()):
                print("    Результат расходится с эталоном.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--case", metavar="ID", help="показать один сценарий, например B4"
    )
    parser.add_argument("--step", type=int, help="исполнить только первые N событий")
    parser.add_argument("--json", action="store_true", help="машинно-читаемый вывод")
    parser.add_argument(
        "--data", type=Path, default=DEFAULT_DATA, help="путь к учебным данным"
    )
    args = parser.parse_args()
    try:
        data = json.loads(args.data.read_text(encoding="utf-8"))
        report = compare(data, case_id=args.case, step=args.step)
    except (OSError, KeyError, ValueError) as error:
        parser.error(str(error))
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        render(report, data, detailed=args.case is not None)


if __name__ == "__main__":
    main()
