"""Сравнить три способа собрать сводку из трёх журналов выпусков."""

import argparse
import asyncio
import json
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter

ROOT = Path(__file__).resolve().parent
MODES = {
    "sequential": "Последовательно, один агент",
    "parallel": "Параллельно, один агент",
    "delegated": "Параллельно, три исполнителя",
}
RULES = {
    "local": "поправки к изменениям своего журнала",
    "linked": "все поправки со ссылками на исходные изменения",
}


@dataclass
class ReleaseLog:
    source_id: str
    delay_ms: int
    entries: list
    reads: int = 0

    async def read(self):
        if self.reads:
            raise RuntimeError(f"Журнал {self.source_id} уже прочитан в этом прогоне")
        self.reads += 1
        await asyncio.sleep(self.delay_ms / 1000)
        return self.entries


async def worker(log, handoff):
    """Каждый исполнитель читает свой журнал и отправляет одну выдержку."""
    entries = await log.read()
    if handoff == "linked":
        return entries
    local_changes = {entry["id"] for entry in entries if entry["kind"] == "change"}
    return [
        entry for entry in entries
        if entry["kind"] == "change" or entry["target"] in local_changes
    ]


def assemble(batches, *, pending=None):
    """Отложить поправку без исходной строки можно только при неполном наборе журналов."""
    entries = [entry for batch in batches for entry in batch]
    report = {
        entry["id"]: {"text": entry["text"], "evidence": [entry["id"]]}
        for entry in entries if entry["kind"] == "change"
    }
    # Поправка может прийти раньше исходного сообщения.
    for entry in entries:
        if entry["kind"] == "amend":
            target = entry["target"]
            if target not in report:
                if pending is not None:
                    pending[entry["id"]] = target
                    continue
                raise ValueError(f"Для поправки {entry['id']} отсутствует запись {target}")
            if len(report[target]["evidence"]) != 1:
                raise ValueError(f"У записи {target} больше одной поправки")
            report[target] = {"text": entry["text"], "evidence": [target, entry["id"]]}
    return report


async def run(sources, logs, mode, handoff):
    journals = [
        ReleaseLog(source["id"], source["delay_ms"], logs[source["id"]])
        for source in sources
    ]
    started = perf_counter()
    if mode == "sequential":
        batches = []
        for journal in journals:
            batches.append(await journal.read())
    elif mode == "parallel":
        batches = await asyncio.gather(*(journal.read() for journal in journals))
    else:
        batches = await asyncio.gather(*(worker(journal, handoff) for journal in journals))

    report = assemble(batches)
    elapsed_ms = round((perf_counter() - started) * 1000, 1)
    delays = [journal.delay_ms for journal in journals]
    handoffs = {}
    if mode == "delegated":
        handoffs = {
            journal.source_id: [entry["id"] for entry in batch]
            for journal, batch in zip(journals, batches, strict=True)
        }
    return {
        "reads": sum(journal.reads for journal in journals),
        "messages": len(handoffs),
        "wait_ms": sum(delays) if mode == "sequential" else max(delays),
        "elapsed_ms": elapsed_ms,
        "read_ids": {
            journal.source_id: [entry["id"] for entry in journal.entries]
            for journal in journals if journal.reads
        },
        "handoffs": handoffs,
        "report": report,
    }


def evaluate(report, expected):
    all_ids = report.keys() | expected.keys()
    correct = sum(report.get(key) == expected.get(key) for key in all_ids)
    return {"correct": correct, "total": len(all_ids)}


async def compare(data, cases, handoff):
    sources = data["sources"]
    if len(sources) != 3 or len({source["id"] for source in sources}) != 3:
        raise ValueError("Для опыта нужны три разных журнала")
    results = []
    for case in cases:
        runs = {}
        for mode in MODES:
            result = await run(sources, case["logs"], mode, handoff)
            result["score"] = evaluate(result["report"], case["expected"])
            runs[mode] = result
        results.append({"id": case["id"], "title": case["title"], "runs": runs})
    return {"handoff": handoff, "results": results}


def print_results(comparison, detailed):
    print(f"Правило передачи поправок — {RULES[comparison['handoff']]}.")
    for case in comparison["results"]:
        print(f"\n{case['id']}. {case['title']}")
        for mode, result in case["runs"].items():
            score = result["score"]
            print(
                f"  {MODES[mode]} — верно {score['correct']}/{score['total']}, "
                f"чтений {result['reads']}, сообщений {result['messages']}, "
                f"ожидание по расписанию {result['wait_ms']} мс, "
                f"измерено {result['elapsed_ms']} мс."
            )
            if detailed:
                for source_id, read_ids in result["read_ids"].items():
                    print(f"    {source_id} прочитан — {', '.join(read_ids) or 'пусто'}")
                    if mode == "delegated":
                        sent = result["handoffs"][source_id]
                        print(f"      Передано — {', '.join(sent) or 'пусто'}")
                for row in result["report"].values():
                    print(f"    [{', '.join(row['evidence'])}] {row['text']}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", metavar="ID", help="показать ход одного сценария")
    parser.add_argument("--handoff", choices=RULES, default="local", help="правило выдержки")
    parser.add_argument("--data", type=Path, default=ROOT / "data.json", help="файл сценариев")
    parser.add_argument("--json", action="store_true", help="вывести полный результат в JSON")
    args = parser.parse_args()
    try:
        data = json.loads(args.data.read_text(encoding="utf-8"))
        cases = data["cases"]
        if args.case is not None:
            cases = [case for case in cases if case["id"] == args.case]
            if not cases:
                raise ValueError(f"Неизвестный сценарий {args.case}")
        comparison = asyncio.run(compare(data, cases, args.handoff))
    except (OSError, KeyError, ValueError) as error:
        parser.error(str(error))
    if args.json:
        print(json.dumps(comparison, indent=2, ensure_ascii=False))
    else:
        print_results(comparison, args.case is not None)


if __name__ == "__main__":
    main()
