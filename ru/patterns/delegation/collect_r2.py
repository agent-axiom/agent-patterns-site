"""Собрать сводку для R2 и показать запись API-41 с её основаниями."""

import asyncio
import json

from experiment import ROOT, ReleaseLog, assemble, worker


async def collect(journals, handoff=None):
    if handoff is None:
        batches = await asyncio.gather(*(log.read() for log in journals))
    else:
        batches = await asyncio.gather(*(worker(log, handoff) for log in journals))
    return assemble(batches)


def main():
    data = json.loads((ROOT / "data.json").read_text(encoding="utf-8"))
    case = next(case for case in data["cases"] if case["id"] == "R2")
    journals = [
        ReleaseLog(source["id"], source["delay_ms"], case["logs"][source["id"]])
        for source in data["sources"]
    ]
    report = asyncio.run(collect(journals, handoff="linked"))
    row = report["API-41"]
    print(f"[{', '.join(row['evidence'])}] {row['text']}")


if __name__ == "__main__":
    main()
