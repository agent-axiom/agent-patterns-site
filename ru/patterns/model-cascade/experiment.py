"""Цена разбора обращений при фиксированных тарифах и сохранённых ответах моделей."""

import argparse
import json
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parent
MODES = {"compact": "Компактная модель", "large": "Дорогая модель", "cascade": "Каскад"}
GATES = ("schema", "grounded")
CONTROL_FIELDS = {"stale-qty": "answer", "qty-type": "typed_answer",
                  "duplicate-qty": "duplicate_raw"}
ACTIONS = ("add", "remove", "set", "check")
ORDER = re.compile(r"Z-[0-9]{4}")
MAX_SAFE_INT = 2**53 - 1
DEFAULT_BUDGET = 6


def read(name):
    return json.loads((ROOT / name).read_text(encoding="utf-8"))


def invalid_constant(token):
    raise ValueError(f"{token} не входит в JSON")


class DuplicateField(ValueError):
    pass


def unique_fields(pairs):
    fields = {}
    for key, value in pairs:
        if key in fields:
            raise DuplicateField(key)
        fields[key] = value
    return fields


def parse(raw):
    """Проверить контракт целиком. Возвращаем ответ и список нарушений."""
    try:
        answer = json.loads(raw, parse_constant=invalid_constant, object_pairs_hook=unique_fields)
    except DuplicateField:
        return None, ["duplicate"]
    except ValueError:
        return None, ["json"]
    if not isinstance(answer, dict) or set(answer) != {"order", "action", "qty"}:
        return None, ["fields"]

    order, action, qty = answer["order"], answer["action"], answer["qty"]
    errors = []
    if not isinstance(order, str) or not ORDER.fullmatch(order):
        errors.append("order")
    if action not in ACTIONS:
        errors.append("action")
    if action == "check":
        if qty is not None:
            errors.append("qty")
    elif not (type(qty) in (int, float) and 1 <= qty <= MAX_SAFE_INT and int(qty) == qty):
        errors.append("qty")
    if errors:
        return None, errors
    if qty is not None:
        answer["qty"] = int(qty)
    return answer, []


def mentioned(value, text):
    return re.search(r"(?<!\w)" + re.escape(value) + r"(?!\w)", text) is not None


def gate_errors(answer, schema_errors, text, gate):
    if schema_errors or gate == "schema":
        return schema_errors
    errors = []
    if not mentioned(answer["order"], text):
        errors.append("order_source")
    if answer["qty"] is not None and not mentioned(str(answer["qty"]), ORDER.sub(" ", text)):
        errors.append("qty_source")
    return errors


def route(case, mode, gate, budget, tariffs, call):
    """Принимает только текст, тарифы и функцию вызова. Эталон здесь недоступен."""
    calls = []
    cost = 0

    def request(model):
        nonlocal cost
        calls.append(model)
        cost += tariffs[model]
        return parse(call(model, case["id"]))

    model = "large" if mode == "large" else "compact"
    answer, errors = None, []
    if tariffs[model] > budget:
        reason = "budget_initial"
    else:
        answer, schema_errors = request(model)
        reason = "direct"
        if mode == "cascade":
            errors = gate_errors(answer, schema_errors, case["text"], gate)
            if not errors:
                reason = "accepted"
            elif cost + tariffs["large"] <= budget:
                answer, _ = request("large")
                reason = "fallback"
            else:
                answer = None
                reason = "budget_fallback"
    return {"id": case["id"], "calls": calls, "cost": cost,
            "output": answer, "reason": reason, "gate_errors": errors}


def evaluate(row, expected):
    if row["reason"] in ("budget_initial", "budget_fallback"):
        status = "withheld"
    elif row["output"] is None:
        status = "invalid"
    elif row["output"] == expected:
        status = "correct"
    else:
        status = "wrong"
    return {**row, "status": status, "correct": status == "correct"}


def summarize(rows):
    counts = {s: sum(r["status"] == s for r in rows)
              for s in ("correct", "wrong", "invalid", "withheld")}
    correct = counts["correct"]
    cost = sum(r["cost"] for r in rows)
    return {
        "total": len(rows), **counts,
        "calls": sum(len(r["calls"]) for r in rows),
        "large_calls": sum("large" in r["calls"] for r in rows),
        "escalations": sum(r["reason"] == "fallback" for r in rows),
        "cost": cost,
        "per_correct": {"cost": cost, "correct": correct} if correct else None,
    }


def compare(data, records, expected, *, gate, budget=DEFAULT_BUDGET,
            split="test", case_id=None, control=None, modes=tuple(MODES)):
    if type(budget) is not int or budget < 0:
        raise ValueError("Бюджет должен быть целым неотрицательным числом.")
    if gate not in GATES:
        raise ValueError(f"Неизвестная проверка: {gate}")
    if control is not None and control not in CONTROL_FIELDS:
        raise ValueError(f"Неизвестная подмена: {control}")
    tariffs = data["tariffs"]
    if not all(type(tariffs[k]) is int and tariffs[k] > 0 for k in ("compact", "large")):
        raise ValueError("Для каждого вызова нужен положительный целочисленный тариф.")
    cases = [c for c in data["cases"] if c["split"] == split
             and (case_id is None or c["id"] == case_id)]
    if not cases:
        raise ValueError(f"В наборе {split} нет запрошенных обращений.")

    def replay(model, identifier):
        if control and model == "compact" and identifier == data["control"]["case"]:
            value = data["control"][CONTROL_FIELDS[control]]
            return value if control == "duplicate-qty" else json.dumps(value, ensure_ascii=False)
        return records[model][identifier]

    runs = []
    for mode in modes:
        rows = [evaluate(route(c, mode, gate, budget, tariffs, replay), expected[c["id"]])
                for c in cases]
        runs.append({"mode": mode, "rows": rows, "summary": summarize(rows)})
    return {"split": split, "gate": gate, "budget": budget, "control": control, "runs": runs}


def tune(data, records, expected):
    """Зафиксированный порядок: число верных, расходы, затем простейший вариант."""
    candidates = []
    for gate in GATES:
        report = compare(data, records, expected, split="dev", gate=gate,
                         budget=DEFAULT_BUDGET, modes=("cascade",))
        result = report["runs"][0]["summary"]
        candidates.append({"gate": gate, "correct": result["correct"], "cost": result["cost"]})
    winner = min(candidates, key=lambda x: (-x["correct"], x["cost"]))
    return {"budget": DEFAULT_BUDGET, "gate": winner["gate"], "candidates": candidates}


STATUS = {"correct": "верно", "wrong": "ошибка в полях",
          "invalid": "нарушена схема", "withheld": "ответ удержан из-за лимита"}
REASON = {"direct": "прямой вызов", "accepted": "первый ответ прошёл проверку",
          "fallback": "вызвана вторая модель", "budget_initial": "нет бюджета на первый вызов",
          "budget_fallback": "остатка бюджета не хватило на вторую модель"}


def show(report, detail):
    print(f"Набор {report['split']}, проверка {report['gate']}, "
          f"бюджет на обращение {report['budget']} ед.")
    if report["control"]:
        print(f"Включена учебная подмена ответа компактной модели: {report['control']}.")
    for run in report["runs"]:
        s = run["summary"]
        unit_cost = f"{s['cost'] / s['correct']:.2f}" if s["correct"] else "не определена"
        print(f"\n{MODES[run['mode']]}: верно {s['correct']}/{s['total']}, "
              f"вызовов {s['calls']}, из них дорогих {s['large_calls']}.\n"
              f"Расход {s['cost']} ед., стоимость верного разбора {unit_cost}.")
        if detail:
            row = run["rows"][0]
            print(f"  {row['id']} · {REASON[row['reason']]} · {STATUS[row['status']]}")
            if row["gate_errors"]:
                print("  Проверка первого ответа:", ", ".join(row["gate_errors"]))
            print("  Итог:", json.dumps(row["output"], ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=("dev", "test"), help="набор обращений (по умолчанию test)")
    parser.add_argument("--gate", choices=GATES, help="явно выбрать правило перехода")
    parser.add_argument("--budget", type=int, help="лимит на одно обращение (по умолчанию 6)")
    parser.add_argument("--case", help="показать ход одного обращения в выбранном наборе")
    parser.add_argument("--control", nargs="?", const="stale-qty", choices=tuple(CONTROL_FIELDS),
                        help="включить учебную подмену ответа")
    parser.add_argument("--tune", action="store_true", help="выбрать правило на наборе dev при бюджете 6")
    parser.add_argument("--records", type=Path, default=ROOT / "records.json",
                        help="файл с ответами двух моделей (по умолчанию records.json)")
    parser.add_argument("--json", action="store_true", help="вывести полный отчёт в JSON")
    args = parser.parse_args()
    if args.tune and any(v is not None for v in (args.gate, args.case, args.budget, args.control, args.split)):
        parser.error("--tune использует набор dev, бюджет 6 и исходные ответы без подмены.")
    try:
        data, expected = read("cases.json"), read("expected.json")
        records = json.loads(args.records.read_text(encoding="utf-8"))
        if args.tune:
            report = tune(data, records, expected)
        else:
            report = compare(data, records, expected, gate=args.gate or read("policy.json")["gate"],
                             budget=DEFAULT_BUDGET if args.budget is None else args.budget,
                             split=args.split or "test", case_id=args.case, control=args.control)
    except (OSError, KeyError, ValueError, TypeError) as exc:
        parser.error(str(exc))
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    elif args.tune:
        for c in report["candidates"]:
            print(f"{c['gate']}: верно {c['correct']}, расход {c['cost']} ед.")
        print("Правило по итогам dev:", report["gate"])
    else:
        show(report, args.case is not None)


if __name__ == "__main__":
    main()
