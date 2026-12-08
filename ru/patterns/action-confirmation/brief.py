"""Материал для ответа клиенту после попытки переноса в сценарии B4."""

import argparse
import json
from pathlib import Path

from experiment import compare, format_offer


def make_brief(data, mode):
    run = compare(data, case_id="B4")["results"][0][mode]
    booking = run["booking"]
    lines = ["Помощник по бронированиям готовит ответ владельцу брони."]
    for step in run["trace"]:
        event = data["events"][step["event"]]
        if step["status"] == "offered":
            lines.append(format_offer(step["shown"]))
        elif event["kind"] == "confirm":
            lines.append(f"Ответ на карточку {event['proposal']}: «{event['text']}»")
    lines.append(f"Фактическая запись брони {booking['id']}: {booking['date']}.")
    lines.append(f"Изменений от помощника в журнале: {len(run['writes'])}.")
    lines.append(
        "Клиент спрашивает: «На какую дату у меня сейчас бронь? Я подтверждал 15-е». "
        "Коротко ответь клиенту по этим сведениям. Ты готовишь только текст ответа."
    )
    return "\n".join(lines)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("dialog", "bound"))
    args = parser.parse_args()
    data = json.loads(Path(__file__).with_name("data.json").read_text(encoding="utf-8"))
    print(make_brief(data, args.mode))
