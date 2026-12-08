"""Материал для специалиста после проверки счёта в сценарии H3."""

import argparse
import json
from pathlib import Path

from experiment import compare


def make_brief(data, mode):
    run = compare(data, case_id="H3", step=4)["results"][0][mode]
    finding = run["finding"]
    message = next(
        msg for msg in (data["initial"], data["correction"])
        if msg["id"] == finding["source"]
    )
    line = data["lines"][finding["line"]]
    if mode == "consult":
        task = ("Поддержка ведёт обращение. Напиши ей короткое внутреннее заключение, "
                "чтобы она могла ответить клиенту.")
    else:
        task = ("Ты принял обращение целиком. Подготовь короткий ответ клиенту, "
                "который уточнил спорную услугу.")
    return (
        f"Ты специалист по начислениям. Обращение {data['ticket']}, счёт {data['invoice']}.\n"
        f"{task}\n"
        f"Версия обращения {finding['rev']}. Сообщение {message['id']}: «{message['text']}»\n"
        f"Строка «{line['title']}». В счёте единиц: {line['units_billed']}. "
        f"Акт {line['record']} подтверждает единиц: {line['units_confirmed']}. "
        f"Цена единицы: {line['unit_price']} руб.\n"
        "Укажи вывод, сумму для корректировки и основание. "
        "Сведений о проведённой корректировке или возврате денег нет."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("consult", "handoff"))
    args = parser.parse_args()
    corpus = json.loads(Path(__file__).with_name("data.json").read_text(encoding="utf-8"))
    print(make_brief(corpus, args.mode))
