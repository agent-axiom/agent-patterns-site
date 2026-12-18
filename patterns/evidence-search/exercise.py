"""E18. Open at most four passages, then check what the evidence supports."""

import argparse
import json
from datetime import date, timedelta
from pathlib import Path

from conflict import choose
from effective_date import covers

DATA = Path(__file__).with_name("exercise.json")


def check(task, reads, channel):
    if len(reads) > task["budget"]:
        raise ValueError("Read budget exceeded")
    opened = {key: task["docs"][key] for key in reads}
    submitted = date.fromisoformat(task["submitted"])
    signed = date.fromisoformat(task["signed"])
    active = [r["rule"] for r in task["editions"] if covers(r, submitted)]
    edition = active[0] if len(active) == 1 else None
    result = {
        "reads": reads, "remaining": task["budget"] - len(reads),
        "edition": edition, "day": (submitted - signed).days,
        "deadline": None, "fee": None,
    }

    # The fee is independent of the dispute about the deadline.
    for key, doc in opened.items():
        if doc.get("format") == "digital" and doc["channel"] == channel:
            result["fee"] = {"rubles": doc["rubles"], "refs": [key]}

    if edition is None:
        return {**result, "reason": "calendar"}
    missing = [key for key in (edition, "S") if key not in opened]
    if missing:
        return {**result, "reason": "missing", "missing": missing}

    limits = {key: opened[key]["days"] for key in (edition, "S")}
    register = opened.get("P")
    winner = None
    if register and set(register["pair"]) == set(limits):
        winner = register["by_channel"].get(channel)
    source, reason = choose(limits, "priority", winner)
    if source is not None:
        limit = limits[source]
        result["deadline"] = {
            "source": source, "days": limit,
            "last_date": (signed + timedelta(days=limit)).isoformat(),
            "on_time": result["day"] <= limit,
            "refs": [edition, "S"] + (["P"] if reason == "precedence" else []),
        }
    return {**result, "reason": reason}


def show(report, lang):
    ru = lang == "ru"
    print(" → ".join(report["reads"]))
    print(f"edition={report['edition']} [calendar]  day={report['day']}")
    rule = report["deadline"]
    if rule:
        verdict = ("вовремя" if ru else "on time") if rule["on_time"] else (
            "поздно" if ru else "late"
        )
        print(f"{rule['source']} → {rule['last_date']} · "
              f"{verdict} [{', '.join(rule['refs'])}]")
    else:
        label = "Срок не установлен" if ru else "Deadline unresolved"
        print(label, report["reason"], *report.get("missing", []))
    if report["fee"] is None:
        print("Цена неизвестна" if ru else "Fee unknown")
    else:
        fee = report["fee"]
        unit = "руб." if ru else "RUB"
        print(f"{fee['rubles']} {unit} [{fee['refs'][0]}]")


def main():
    task = json.loads(DATA.read_text(encoding="utf-8"))
    docs = task["docs"]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reads", nargs="*", metavar="ID")
    parser.add_argument("--play", action="store_true")
    parser.add_argument("--channel", choices=("portal", "email"), default="portal")
    parser.add_argument("--lang", choices=("ru", "en"), default="en")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    lang = args.lang
    ru = lang == "ru"
    budget = task["budget"]
    reads = [key.upper() for key in args.reads]
    if len(reads) > budget or any(key not in docs for key in reads):
        parser.error(f"Use up to {budget} IDs from {', '.join(docs)}")
    if args.play:
        if reads or args.json:
            parser.error("Use --play without IDs or --json")
        print(f"E18 · {args.channel} · {task['signed']} → {task['submitted']}")
        print("Электронная копия акта. Успели ли мы? Сколько стоит копия?" if ru else
              "Digital copy. Did we apply in time? How much does it cost?")
        print(task["calendar"][lang])
        for key, doc in docs.items():
            print(key, doc[lang][0])
        while len(reads) < budget:
            key = input(f"{len(reads) + 1}/{budget} > ").strip().upper()
            if key not in docs:
                print(", ".join(docs))
                continue
            reads.append(key)
            print(key, docs[key][lang][1])
        input("Запишите ответ и нажмите Enter." if ru else "Write your reply and press Enter.")
    if not reads:
        parser.error("Use --play or supply document IDs")
    report = check(task, reads, args.channel)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        show(report, lang)
        if args.play:
            base = "https://agent-axiom.github.io/agent-patterns-site/"
            page = base + ("ru/" if ru else "") + "patterns/evidence-search/sources.html"
            for key in dict.fromkeys(["calendar", *reads]):
                print(f"[{key}] {page}#e18-{key.lower()}")


if __name__ == "__main__":
    main()
