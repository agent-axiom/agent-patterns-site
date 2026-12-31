"""Собрать сводку из трёх сохранённых ответов Codex и проверить её по эталону."""

import json
from pathlib import Path

from experiment import assemble, evaluate

ROOT = Path(__file__).resolve().parent


def input_lines(name, entries):
    """Формат журнала в сохранённом запросе R2."""
    lines = [f"{name}:"]
    for entry in entries:
        link = f"Поправка к {entry['target']}. " if entry["kind"] == "amend" else ""
        lines.append(f"{entry['id']}. {link}{entry['text']}")
    return lines


def replay(data, recording):
    cases = [case for case in data["cases"] if case["id"] == recording["case"]]
    if len(cases) != 1:
        raise ValueError(f"В данных нужен один сценарий с ID {recording['case']}")
    case = cases[0]
    sources = [source["id"] for source in data["sources"]]
    source_ids = set(sources)
    if len(sources) != 3 or len(source_ids) != 3:
        raise ValueError("Для опыта нужны три разных источника")
    if set(recording["workers"]) != source_ids or set(case["logs"]) != source_ids:
        raise ValueError("Состав источников в записи ответов и в журналах должен совпадать")

    batches = []
    selected = {}
    seen = set()
    for journal in data["sources"]:
        source = journal["id"]
        worker = recording["workers"][source]
        prompt = worker.get("input")
        expected = input_lines(journal["name"], case["logs"][source])
        if not isinstance(prompt, str) or prompt.splitlines() != expected:
            raise ValueError(f"Сохранённый вход исполнителя {source} не совпадает с журналом")

        available = {}
        for entry in case["logs"][source]:
            entry_id = entry["id"]
            if entry_id in seen:
                raise ValueError(f"Повтор идентификатора {entry_id} в исходных журналах")
            seen.add(entry_id)
            available[entry_id] = entry

        ids = worker["response"]["ids"]
        if not isinstance(ids, list) or not all(isinstance(item, str) for item in ids):
            raise ValueError(f"От {source} ожидался список строк в поле ids")
        if len(set(ids)) != len(ids):
            raise ValueError(f"Исполнитель {source} передал повторяющиеся идентификаторы")
        unknown = set(ids) - available.keys()
        if unknown:
            raise ValueError(f"В журнале {source} отсутствуют записи {', '.join(sorted(unknown))}")
        selected[source] = ids
        batches.append([available[item] for item in ids])

    report = assemble(batches)
    return selected, report, evaluate(report, case["expected"])


def main():
    try:
        data = json.loads((ROOT / "data.json").read_text(encoding="utf-8"))
        recording = json.loads((ROOT / "recorded.json").read_text(encoding="utf-8"))
        selected, report, score = replay(data, recording)
    except (OSError, KeyError, TypeError, ValueError) as error:
        raise SystemExit(f"Не удалось проверить сохранённые ответы — {error}") from None

    print(f"Сохранённые ответы Codex для {recording['case']}")
    for source, ids in selected.items():
        print(f"  {source} передал — {', '.join(ids) or 'пусто'}")
    print("Сводка с основаниями")
    for row in report.values():
        print(f"  [{', '.join(row['evidence'])}] {row['text']}")
    print(f"Совпали текст и основания у {score['correct']} из {score['total']} строк.")


if __name__ == "__main__":
    main()
