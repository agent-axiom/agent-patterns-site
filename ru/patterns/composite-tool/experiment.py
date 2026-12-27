"""Сопоставить вызовы простых инструментов и вызов get_return_rate."""

import argparse
import json
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from operator import itemgetter
from pathlib import Path


ROOT = Path(__file__).resolve().parent
COUNTS = ("placed", "delivered", "returned")
GRANULARITY = ("total", "channel")


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def validate_request(period, group_by):
    if not isinstance(period, str) or len(period) != 7:
        raise ValueError("Период задаётся в формате ГГГГ-ММ")
    date.fromisoformat(f"{period}-01")
    if group_by not in GRANULARITY:
        raise ValueError("Для group_by укажите total или channel")


class InvalidCounts(ValueError):
    def __init__(self, receipt, field, reason):
        self.detail = {"receipt": receipt, "field": field, "reason": reason}
        super().__init__(f"{receipt}: {field} — {reason}")


def check_counts(row, receipt):
    # Each returned order belongs to the delivered cohort. Placed orders need not.
    for field in ("returned", "delivered"):
        value = row.get(field)
        if type(value) is not int:  # A JSON boolean is not a count.
            raise InvalidCounts(receipt, field, "not_integer")
        if value < 0:
            raise InvalidCounts(receipt, field, "negative")
    if row["returned"] > row["delivered"]:
        raise InvalidCounts(receipt, "returned", "exceeds_delivered")


def empty_result(status, period, group_by):
    return {
        "status": status,
        "period": period,
        "group_by": group_by,
        "snapshot": None,
        "version": None,
        "numerator_key": None,
        "denominator_key": None,
        "unit": None,
        "values": [],
    }


class Tools:
    def __init__(self, data):
        self.data = data
        self.trace = []

    def get_definition(self, metric):
        return self.data["definitions"][metric]

    def get_unit(self, unit_id):
        return self.data["units"][unit_id]

    def get_counts(self, period, group_by):
        validate_request(period, group_by)
        grouped = {}
        for index, row in enumerate(self.data["rows"], start=1):
            if row["period"] == period:
                check_counts(row, row.get("receipt", f"R{index}"))
                channel = "Все каналы" if group_by == "total" else row["channel"]
                totals = grouped.setdefault(channel, dict.fromkeys(COUNTS, 0))
                for key in COUNTS:
                    totals[key] += row[key]
        return [{"channel": label, **counts} for label, counts in grouped.items()]

    def call(self, name, args):
        methods = {
            "get_definition": self.get_definition,
            "get_counts": self.get_counts,
            "get_unit": self.get_unit,
        }
        if name not in methods or not isinstance(args, dict):
            raise ValueError(f"Неизвестный вызов или неверные аргументы: {name}")
        try:
            result = methods[name](**args)
        except InvalidCounts as error:
            self.trace.append({"name": name, "args": args, "error": error.detail})
            raise
        self.trace.append({"name": name, "args": args, "result": result})
        return result

    def get_return_rate(self, period, group_by):
        """Один доступный агенту вызов. Контракт возвращает общий показатель."""
        validate_request(period, group_by)
        if group_by != "total":
            return empty_result("unsupported_grain", period, group_by)
        definition = self.call("get_definition", {"metric": "return_rate"})
        try:
            counts = self.call("get_counts", {"period": period, "group_by": group_by})
        except InvalidCounts as error:
            return {**empty_result("invalid_counts", period, group_by), "error": error.detail}
        unit = self.call("get_unit", {"unit_id": definition["unit_id"]})
        return calculate(
            counts,
            unit,
            period,
            group_by,
            self.data["snapshot"],
            definition["version"],
            definition["numerator"],
            definition["denominator"],
        )


def calculate(
    counts, unit, period, group_by, snapshot, version, numerator, denominator
):
    if numerator not in COUNTS or denominator not in COUNTS:
        raise ValueError("Для формулы нужны поля счётчиков из get_counts")
    values = []
    quantum = Decimal(1).scaleb(-unit["decimals"])
    for row in counts:
        n, d = row[numerator], row[denominator]
        value = None
        if d:
            rate = Decimal(n) * unit["multiplier"] / d
            value = float(rate.quantize(quantum, rounding=ROUND_HALF_UP))
        values.append(
            {
                "channel": row["channel"],
                "status": "ok" if d else "zero_denominator",
                "numerator": n,
                "denominator": d,
                "value": value,
            }
        )
    status = "ok"
    if not values:
        status = "no_data"
    elif all(row["status"] == "zero_denominator" for row in values):
        status = "zero_denominator"
    return {
        "status": status,
        "period": period,
        "group_by": group_by,
        "snapshot": snapshot,
        "version": version,
        "numerator_key": numerator,
        "denominator_key": denominator,
        "unit": unit["symbol"],
        "values": values,
    }


def replay_agent(data, actions, wrong_denominator=False):
    tools = Tools(data)
    observed = {}
    for index, action in enumerate(actions):
        name, args = action["name"], action["args"]
        if name != "finish":
            try:
                output = tools.call(name, args)
            except InvalidCounts as error:
                result = {**empty_result("invalid_counts", **args), "error": error.detail}
                break
            observed[name] = (args, output)
            continue
        if index != len(actions) - 1:
            raise ValueError("После finish не должно быть новых действий")
        if set(args) != {"numerator", "denominator"}:
            raise ValueError("Для finish нужны поля numerator и denominator")
        if not {"get_definition", "get_counts", "get_unit"} <= observed.keys():
            raise ValueError("Для finish нужны ответы всех трёх инструментов")
        _, definition = observed["get_definition"]
        count_args, counts = observed["get_counts"]
        unit_args, unit = observed["get_unit"]
        if definition["unit_id"] != unit_args["unit_id"]:
            raise ValueError("Получена другая единица измерения")
        result = calculate(
            counts,
            unit,
            count_args["period"],
            count_args["group_by"],
            data["snapshot"],
            definition["version"],
            args["numerator"],
            "placed" if wrong_denominator else args["denominator"],
        )
        break
    else:
        raise ValueError("Агент не завершил расчёт действием finish")
    return {
        "result": result,
        "trace": tools.trace,
        "external_calls": len(tools.trace),
        "source_reads": len(tools.trace),
    }


def call_composite(data, period, group_by):
    tools = Tools(data)
    result = tools.get_return_rate(period, group_by)
    call = {
        "name": "get_return_rate",
        "args": {"period": period, "group_by": group_by},
        "result": result,
        "reads": tools.trace,
    }
    return {
        "result": result,
        "trace": [call],
        "external_calls": 1,
        "source_reads": len(tools.trace),
    }


def matches_expected(actual, expected):
    # The order of channels in the answer is immaterial.
    sort_key = itemgetter("channel")
    return {**actual, "values": sorted(actual["values"], key=sort_key)} == {
        **expected,
        "values": sorted(expected["values"], key=sort_key),
    }


def compare(data, cases, decisions, expected, wrong_denominator):
    results = []
    for case in cases:
        case_id = case["id"]
        agent = replay_agent(data, decisions[case_id], wrong_denominator)
        # Pass both implementations the period and grouping selected by the agent.
        scope = agent["result"]
        composite = call_composite(data, scope["period"], scope["group_by"])
        reference = {**expected["contract"], **expected["cases"][case_id]}
        for branch in (agent, composite):
            branch["matches_expected"] = matches_expected(branch["result"], reference)
        results.append(
            {
                "id": case_id,
                "question": case["question"],
                "agent": agent,
                "composite": composite,
            }
        )
    return {"wrong_denominator": wrong_denominator, "results": results}


def format_result(result):
    if result["status"] == "invalid_counts":
        error = result["error"]
        return f"invalid_counts: {error['receipt']}, {error['field']} — {error['reason']}"
    if result["status"] == "unsupported_grain":
        return "Разбивка по каналам недоступна."
    if result["status"] == "no_data":
        return "За запрошенный период нет строк."
    lines = []
    for row in result["values"]:
        n, d = row["numerator"], row["denominator"]
        value = (
            "не определено (нулевой знаменатель)"
            if d == 0
            else f"{row['value']:g} {result['unit']}"
        )
        lines.append(f"{row['channel']}: {n} / {d} → {value}")
    return "; ".join(lines)


def print_comparison(report):
    if report["wrong_denominator"]:
        print("Учебная подмена: агенту в шаге finish подставлен знаменатель placed.\n")
    for row in report["results"]:
        print(f"{row['id']}  {row['question']}")
        for key, title in (
            ("agent", "Отдельные вызовы"),
            ("composite", "Составной инструмент"),
        ):
            branch = row[key]
            result = branch["result"]
            calls = " → ".join(call["name"] for call in branch["trace"])
            print(f"  {title}: {calls}")
            print(f"    {format_result(result)}")
            if result["version"] is not None:
                print(
                    f"    {result['period']}, срез {result['snapshot']}, версия {result['version']}: "
                    f"{result['numerator_key']} / {result['denominator_key']}, {result['unit']}"
                )
            mark = "да" if branch["matches_expected"] else "нет"
            print(
                f"    Внешних вызовов: {branch['external_calls']}. Обращений к источникам: "
                f"{branch['source_reads']}. Совпадает с эталоном: {mark}."
            )
        print()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--case", metavar="ID", help="показать один запрос, например M2"
    )
    parser.add_argument(
        "--decisions",
        type=Path,
        default=ROOT / "decisions.json",
        help="запись шагов агента",
    )
    parser.add_argument(
        "--wrong-denominator",
        action="store_true",
        help="подменить знаменатель агента на placed",
    )
    parser.add_argument(
        "--json", action="store_true", help="вывести отчёт и ответы инструментов в JSON"
    )
    parser.add_argument(
        "--call", metavar="JSON", help="выполнить один базовый или составной инструмент"
    )
    args = parser.parse_args()
    try:
        data = load_json(ROOT / "data.json")
        if args.call is not None:
            action = json.loads(args.call)
            tools = Tools(data)
            if action["name"] == "get_return_rate":
                output = tools.get_return_rate(**action["args"])
            else:
                try:
                    output = tools.call(action["name"], action["args"])
                except InvalidCounts as error:
                    output = {"status": "invalid_counts", "error": error.detail}
            print(json.dumps(output, ensure_ascii=False))
            return
        cases = [
            case
            for case in data["cases"]
            if args.case is None or case["id"] == args.case
        ]
        if not cases:
            raise ValueError(f"Неизвестный запрос: {args.case}")
        report = compare(
            data,
            cases,
            load_json(args.decisions),
            load_json(ROOT / "expected.json"),
            args.wrong_denominator,
        )
    except (OSError, KeyError, TypeError, ValueError) as error:
        parser.error(str(error))
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print_comparison(report)


if __name__ == "__main__":
    main()
