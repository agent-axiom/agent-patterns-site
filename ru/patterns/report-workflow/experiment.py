"""Два пути от запроса до реестра. Повторный запуск работает на сохранённых ответах."""

import argparse
from copy import deepcopy
import json
from pathlib import Path
import re


ROOT = Path(__file__).resolve().parent
BUDGET = 9
PRICE = {"compact": 1, "large": 3, "ask": 1, "site": 1, "market": 1,
         "archive": 1, "review": 1, "append": 1, "journal": 1}
CHANNELS = ("site", "market")
FLAGS = ("clarify", "archive", "reconcile")
BASELINE = dict(clarify=False, archive=False, reconcile=False, threshold=None)
MONTH = re.compile(r"(?<![0-9])([0-9]{4}-(?:0[1-9]|1[0-2]))(?![0-9])")
REVIEWER = "руководитель смены"


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def same_content(left, right):
    """Каноническая запись различает число 0 и логическое false в данных JSON."""
    return json.dumps(left, sort_keys=True) == json.dumps(right, sort_keys=True)


def unique_fields(pairs):
    fields = {}
    for key, value in pairs:
        if key in fields:
            raise ValueError(f"Повтор поля {key}")
        fields[key] = value
    return fields


def parse_brief(raw):
    try:
        result = json.loads(raw, object_pairs_hook=unique_fields)
    except (ValueError, TypeError, RecursionError):
        return None
    if not isinstance(result, dict) or set(result) != {"period", "partial"}:
        return None
    if type(result["partial"]) is not bool:
        return None
    period = result["period"]
    if period is not None and (not isinstance(period, str) or not MONTH.fullmatch(period)):
        return None
    return result


def brief_risk(brief, months):
    if brief is None:
        return 2
    if brief["period"] is None:
        return 2 if months else 0
    if brief["period"] not in months:
        return 2
    return int(len(months) >= 2)


class Halt(Exception):
    """Остановить исполнение до вызова, не прошедшего проверку бюджета."""


class Meter:
    prices = PRICE

    def __init__(self, budget):
        self.budget = budget
        self.spent = 0
        self.trace = []

    def note(self, op, detail, cost=0):
        self.trace.append({"op": op, "cost": cost, "spent": self.spent, "detail": detail})

    def call(self, op, action, describe):
        cost = self.prices[op]
        if self.spent + cost > self.budget:
            self.note("limit", f"На {op} нужно {cost} ед., осталось {self.budget - self.spent}.")
            raise Halt("budget")
        self.spent += cost
        result = action()
        self.note(op, describe(result), cost)
        return result


# Условия заказчика заданы отдельно от ответов моделей и эталонов оценивания.
PERMISSIONS = read(ROOT / "permissions.json")


def single_channels(case, period, *, amended=False):
    """Какие каналы заказчик разрешил предъявить по отдельности?"""
    grant = PERMISSIONS.get(case["id"])
    if not grant or grant["text"] != case["text"] or grant["period"] != period:
        return ()
    if grant.get("requires_amendment") and amended is not True:
        return ()
    return tuple(grant["single_channels"])


class Registry:
    """Учебная внешняя система. Ответственный подтверждает точное содержимое."""

    def __init__(self, case=None, *, amended=False):
        self.case = case
        self.amended = amended
        self.rows = []
        self.approved = {}

    def allows(self, request, report):
        if self.case is not None and self.case["id"] != request:
            return False
        if not isinstance(report, dict) or not isinstance(report.get("lines"), list):
            return False
        for line in report["lines"]:
            if (not isinstance(line, dict) or line.get("channel") not in CHANNELS
                    or not isinstance(line.get("source"), str) or not line["source"].strip()
                    or type(line.get("value")) is not int or line["value"] < 0):
                return False
        channels = [line["channel"] for line in report["lines"]]
        missing = [key for key in CHANNELS if key not in channels]
        if report.get("missing") != missing:
            return False
        if not missing:
            return len(channels) == len(CHANNELS)
        if self.case is None or len(channels) != 1 or "total" not in report or report["total"] is not None:
            return False
        allowed = single_channels(self.case, report.get("period"), amended=self.amended)
        return channels[0] in allowed

    def review(self, request, report, decision):
        if decision != "approve" or not self.allows(request, report):
            self.approved.pop(request, None)
            return None
        approval = {"request": request, "reviewer": REVIEWER, "report": deepcopy(report)}
        self.approved[request] = deepcopy(approval)
        return approval

    def append(self, request, report, approval):
        if (not approval or not self.allows(request, report)
                or not same_content(approval, self.approved.get(request))
                or not same_content(approval["report"], report)):
            raise ValueError("Регистрация требует решения по этой версии отчёта.")
        row_id = f"R{len(self.rows) + 1}"
        self.rows.append(deepcopy({"id": row_id, "request": request, "report": report,
                                   "approval": approval}))
        return row_id

    def lookup(self, request, report, approval):
        return [r["id"] for r in self.rows if r["request"] == request
                and same_content(r["report"], report) and same_content(r["approval"], approval)]


def read_channel(meter, source, channel, period, docs):
    def describe(doc):
        if doc is None:
            return f"Источник {source} недоступен для {period}."
        if not isinstance(doc, dict) or not {"id", "period", "channel", "value"} <= doc.keys():
            return f"В ответе {source} отсутствуют обязательные поля документа. Отклонено."
        return (f"{doc['id']} · {doc['period']} · {doc['channel']} · {doc['value']}. "
                + ("Принято." if usable(doc) else "Отклонено."))

    def usable(doc):
        return (isinstance(doc, dict) and doc.get("period") == period and doc.get("channel") == channel
                and isinstance(doc.get("id"), str) and bool(doc["id"].strip())
                and type(doc.get("value")) is int and doc["value"] >= 0)

    doc = meter.call(source, lambda: docs.get(source), describe)
    if usable(doc):
        return {"channel": channel, "source": doc["id"], "value": doc["value"]}
    return None


def run(case, records, config, budget):
    """Сценарий виден только инструментам по мере их вызова. Эталон сюда не передаётся."""
    meter, registry = Meter(budget), Registry(case)
    request = case["id"]
    report = approval = receipt = None
    lost_ack = False

    def parse_with(model):
        raw = meter.call(model, lambda: records[model][request], lambda text: text)
        return parse_brief(raw)

    def write():
        return meter.call("append", lambda: registry.append(request, report, approval),
                          lambda row_id: f"Реестр принял строку {row_id}.")

    try:
        months = set(MONTH.findall(case["text"]))
        brief = parse_with("compact")
        risk = brief_risk(brief, months)
        threshold = config["threshold"]
        meter.note("risk", f"Риск {risk}. " + ("Каскад отключён." if threshold is None
                                               else f"Порог перехода {threshold}."))
        if threshold is not None and risk >= threshold:
            brief = parse_with("large")
        if brief is None or (brief["period"] is not None and brief["period"] not in months):
            raise Halt("bad_brief")

        period = brief["period"]
        if period is None and config["clarify"]:
            period = meter.call("ask", lambda: case["clarification"],
                                lambda p: f"Пользователь выбрал {p}." if p else "Ответа нет.")
            if period is None:
                raise Halt("no_period")
        elif period is None:
            period = case["default_period"]
            meter.note("default", f"Принят период по умолчанию {period}.")

        docs = case["sources"].get(period, {})
        lines, missing = [], []
        for channel in CHANNELS:
            line = read_channel(meter, channel, channel, period, docs)
            if line is None and channel == "market" and config["archive"]:
                line = read_channel(meter, "archive", channel, period, docs)
            if line is None:
                missing.append(channel)
            else:
                lines.append(line)
        draft = {"period": period, "lines": lines, "missing": missing,
                 "total": None if missing else sum(line["value"] for line in lines)}
        # Не тратим единицу на согласование недопустимого состава отчёта.
        if not registry.allows(request, draft):
            raise Halt("no_data")
        report = draft

        approval = meter.call("review", lambda: registry.review(request, report, case["decision"]),
                              lambda result: "Версия принята ответственным." if result else "Отказ.")
        if approval is None:
            raise Halt("refused")
        receipt = write()
        if case["crash"]:
            receipt = None
            lost_ack = True
            meter.note("crash", "После записи процесс потерял квитанцию. "
                       "В контрольной точке остались поручение, отчёт и согласование.")
            if config["reconcile"]:
                matches = meter.call("journal", lambda: registry.lookup(request, report, approval),
                                     lambda ids: "Квитанции по принятой версии: " + ", ".join(ids))
                if len(matches) != 1:
                    raise Halt("unresolved")
                receipt = matches[0]
            else:
                receipt = write()
        status, reason = "registered", None
    except Halt as exc:
        reason = str(exc)
        status = "unconfirmed" if lost_ack else ("budget" if reason == "budget" else "stopped")
        meter.note("stop", reason)
    return {"id": request, "status": status, "reason": reason, "spent": meter.spent,
            "trace": meter.trace, "report": report, "approval": approval,
            "receipt": receipt, "registry": registry.rows}


def indexed_report(report, key):
    """Копия для сверки с эталоном. Повтор ключа нельзя скрыть заменой строки."""
    if not isinstance(report, dict) or not isinstance(report.get("lines"), list):
        return None
    lines = {}
    for line in report["lines"]:
        name = line.get(key) if isinstance(line, dict) else None
        if not isinstance(name, str) or not name.strip() or name in lines:
            return None
        lines[name] = line
    return {**report, "lines": lines}


def matches_registration(rows, request, expected, key):
    if len(rows) != 1 or rows[0].get("request") != request:
        return False
    stored = rows[0].get("report")
    actual = indexed_report(stored, key)
    if actual is None or not same_content(actual, indexed_report(expected, key)):
        return False
    # С согласованной версией сверяем исходный документ, включая порядок строк.
    approval = {"request": request, "reviewer": REVIEWER, "report": stored}
    return same_content(rows[0].get("approval"), approval)


def assess(row, goal):
    """Проверяется состояние реестра после работы, включая потерю локальной квитанции."""
    rows = row["registry"]
    if goal["outcome"] == "stop":
        correct = not rows and row["status"] == "stopped" and row["reason"] == goal["reason"]
        return {"correct": correct, "accepted": False, "kind": "stop" if correct else "wrong"}
    expected = {key: goal[key] for key in ("period", "lines", "missing", "total")}
    accepted = matches_registration(rows, row["id"], expected, "channel")
    return {"correct": accepted, "accepted": accepted,
            "kind": goal["outcome"] if accepted else "wrong"}


def summarize(rows):
    grades = [r["grade"] for r in rows]
    accepted = sum(g["accepted"] for g in grades)
    cost = sum(r["spent"] for r in rows)
    return {"tasks": len(rows), "correct": sum(g["correct"] for g in grades), "accepted": accepted,
            "full": sum(g["kind"] == "full" for g in grades),
            "partial": sum(g["kind"] == "partial" for g in grades),
            "stops": sum(g["kind"] == "stop" for g in grades), "cost": cost,
            "per_accepted": {"cost": cost, "accepted": accepted} if accepted else None}


def evaluate(cases, goals, records, config, budget):
    rows = []
    for case in cases:
        row = run(case, records, config, budget)
        row["grade"] = assess(row, goals[case["id"]])
        rows.append(row)
    return rows


def compare(data, goals, records, selected, *, split="test", budget=BUDGET, case_id=None):
    if type(budget) is not int or budget < 0:
        raise ValueError("Бюджет должен быть целым неотрицательным числом.")
    cases = [c for c in data["cases"] if case_id is None or c["id"] == case_id]
    if not cases:
        raise ValueError("Поручение не найдено.")
    runs = []
    for mode, config in (("baseline", BASELINE), ("selected", selected)):
        rows = evaluate(cases, goals, records, config, budget)
        runs.append({"mode": mode, "config": config, "rows": rows, "summary": summarize(rows)})
    return {"split": split, "budget": budget, "runs": runs}


def tune(data, goals, records):
    candidates = []
    for threshold in (None, 1, 2):
        for omit in (None, *FLAGS):
            config = {flag: flag != omit for flag in FLAGS}
            config["threshold"] = threshold
            rows = evaluate(data["cases"], goals, records, config, BUDGET)
            candidates.append({"config": config, **summarize(rows)})
    def rank(candidate):
        config = candidate["config"]
        features = sum(config[flag] for flag in FLAGS) + int(config["threshold"] is not None)
        return (-candidate["correct"], candidate["cost"], features)
    return {"budget": BUDGET, "selected": min(candidates, key=rank)["config"], "candidates": candidates}


def display(report):
    if "candidates" in report:
        for item in report["candidates"]:
            print(item["config"], "верно", item["correct"], "расход", item["cost"])
        print("Выбрано:", report["selected"])
        return
    print(f"Лимит на каждое поручение: {report['budget']} ед.")
    for run_result in report["runs"]:
        print("\n" + {"baseline": "Базовая версия", "selected": "Выбранная версия"}[run_result["mode"]])
        for r in run_result["rows"]:
            print(f"{r['id']} · {r['status']} · оценка {r['grade']['kind']} · "
                  f"расход {r['spent']} · строк {len(r['registry'])}")
        s = run_result["summary"]
        unit = f"{s['cost'] / s['accepted']:.2f}" if s["accepted"] else "не определена"
        print(f"Верных исходов {s['correct']}/{s['tasks']}, принято отчётов {s['accepted']}, "
              f"верных остановок {s['stops']}. Всего {s['cost']} ед.; цена принятого отчёта {unit}.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=("dev", "test"))
    parser.add_argument("--budget", type=int)
    parser.add_argument("--case")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--records", type=Path, help="использовать новые ответы двух моделей")
    parser.add_argument("--tune", action="store_true", help="сравнить конфигурации только на dev")
    args = parser.parse_args()
    if args.tune and (args.split is not None or args.budget is not None or args.case is not None):
        parser.error("--tune использует только набор dev и предустановленный лимит 9.")
    split = "dev" if args.tune else args.split or "test"
    try:
        data, goals = read(ROOT / f"{split}.json"), read(ROOT / f"{split}-goals.json")
        records = read(args.records or ROOT / f"records-{split}.json")
        if args.tune:
            report = tune(data, goals, records)
        else:
            report = compare(data, goals, records, read(ROOT / "policy.json")["selected"],
                             split=split, budget=BUDGET if args.budget is None else args.budget,
                             case_id=args.case)
    except (ValueError, KeyError, OSError, TypeError) as error:
        parser.error(str(error))
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        display(report)


if __name__ == "__main__":
    main()
