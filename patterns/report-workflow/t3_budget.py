"""Четыре пути T3 при бюджете 5. Запуск из архива: python3 t3_budget.py."""

import json

from experiment import ROOT, parse_brief, read, run


def show_routes(case, records, policy):
    print(case["text"])
    for archive in (False, True):
        config = {**policy, "archive": archive}
        row = run(case, records, config, budget=5)
        print("  " + ("Открыть архив" if archive else "Пропустить архив"))
        for event in row["trace"]:
            print(f"    {event['op']:8} +{event['cost']} = {event['spent']}  {event['detail']}")
        print(f"    Строк в реестре: {len(row['registry'])}. Квитанция: {row['receipt'] or 'нет'}.")
    print()


def main():
    case = next(c for c in read(ROOT / "test.json")["cases"] if c["id"] == "T3")
    records = read(ROOT / "records-test.json")
    policy = read(ROOT / "policy.json")["selected"]
    show_routes(case, records, policy)

    # Контрольный вариант меняет только требование клиента и его разбор в памяти.
    full_only = {**case, "text": "Составьте полный отчёт за 2027-06. Нужны данные сайта и маркетплейса."}
    for answers in records.values():
        brief = parse_brief(answers["T3"])
        if brief is None:
            raise ValueError("bad_brief")
        brief["partial"] = False
        answers["T3"] = json.dumps(brief)
    show_routes(full_only, records, policy)


if __name__ == "__main__":
    main()
