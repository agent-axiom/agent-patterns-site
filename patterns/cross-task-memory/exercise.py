"""P35–P40. A personal default and an order exception share the same format."""

import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

import forget
import scope


def key(item, level):
    org, kind, owner = scope.key(item, level)
    return org, f"{kind}/{owner}"


def resolve(db, cache, request):
    path = []
    for level in scope.LEVELS["order"]:
        target = key(request, level)
        entry, origin = forget.lookup(db, cache, target)
        path.append({"key": "/".join(target), "origin": origin})
        if entry is not None:
            return dict(format=entry["value"], source=entry["source"], path=path)
    return dict(format=None, source=None, path=path)


def store_from_log(db, cache, target, candidate, confirmations):
    """Use the original confirmation's per-key position, never the extraction time."""
    source = candidate["source"]
    version = confirmations.get((target, source))
    if version is None:
        return 0
    return forget.store(db, cache, target, version, candidate["value"], source)


def run(mode, *, trial=None):
    if trial is not None and mode != "marker":
        raise ValueError("Re-extraction requires the S16 marker")
    data = json.loads(scope.DATA.read_text(encoding="utf-8"))
    anna = dict(org="north", user="U1")
    boris = dict(org="north", user="U2")
    personal = key(anna, "user")
    cache = {}
    answers = {}
    confirmations = {}  # Service-side event positions per key, without format values.

    def ask(case, employee, order):
        answers[case] = resolve(db, cache, {**employee, "order": order})

    with (
        TemporaryDirectory() as folder,
        closing(sqlite3.connect(Path(folder) / "orders.sqlite", autocommit=True)) as db,
    ):
        db.execute("""CREATE TABLE prefs (
            client TEXT, field TEXT, version INTEGER NOT NULL,
            value TEXT, source TEXT, PRIMARY KEY (client, field)
        )""")
        # Replay the previous confirmations, without reading any grading data.
        for event in data["steps"]:
            if "scope" in event:
                target = key(event, event["scope"])
                confirmations[target, event["id"]] = 1
                forget.store(db, cache, target, 1, event["format"], event["id"])

        # Anna's previous order warmed the cache. An old copy is still in transit.
        resolve(db, cache, {**anna, "order": "159"})
        queued = forget.saved(db, personal)
        special = key({**anna, "order": "160"}, "order")
        forget.store(db, cache, special, 1, "PDF", "S15")
        ask("P35", anna, "160")
        ask("P36", boris, "160")

        # S16 withdraws only the personal default. Versions belong to each key.
        forget.forget(db, cache, personal, 2, mode)
        ask("P37", anna, "160")
        ask("P38", anna, "161")
        ask("P39", boris, "162")

        if trial is not None:
            return redeliver(db, cache, anna, boris, confirmations, queued, *trial)
        rows = forget.store(db, cache, personal, **queued)
        ask("P40", anna, "163")
        return {
            "mode": mode,
            "answers": answers,
            "replay_rows": rows,
            "personal": forget.saved(db, personal),
        }


def redeliver(db, cache, anna, boris, confirmations, queued, delivery, policy):
    personal = key(anna, "user")
    # S16 is a withdrawal (v2), never an authorization to restore a format.
    if delivery == "copy":
        candidate = queued
    elif delivery == "reextract":
        candidate = dict(queued, version=3)  # No new customer event.
    elif delivery == "fresh":
        confirmations[personal, "S17"] = 3  # A new request after S16.
        candidate = dict(version=3, value="PDF", source="S17")
    else:
        raise ValueError(delivery)

    if policy == "log":
        rows = store_from_log(db, cache, personal, candidate, confirmations)
    elif policy == "version":
        rows = forget.store(db, cache, personal, **candidate)
    else:
        raise ValueError(policy)

    def sheet(employee, order):
        result = resolve(db, cache, {**employee, "order": order})
        return f"{result['format']}/{result['source']}"

    return {
        "rows": rows,
        "personal": forget.saved(db, personal),
        "order_163": sheet(anna, "163"),
        "order_160": sheet(anna, "160"),
        "boris_162": sheet(boris, "162"),
    }


def compare_reextraction():
    return {
        delivery: {
            policy: run("marker", trial=(delivery, policy))
            for policy in ("version", "log")
        }
        for delivery in ("copy", "reextract", "fresh")
    }


def check(answers, line, ru):
    tokens = line.upper().split()
    if len(tokens) != len(answers):
        raise ValueError("Нужно шесть ответов" if ru else "Enter six answers")
    feedback = {}
    for case, token in zip(answers, tokens):
        if token == "?":
            value, source = None, None
        else:
            value, sep, source = token.partition("/")
            if not sep or not value or not source or "/" in source:
                raise ValueError(f"{case}: PDF/S12, XLSX/S11, CSV/S13, … | ?")
        answer = answers[case]
        if value != answer["format"]:
            feedback[case] = "проверьте формат" if ru else "check format"
        elif source != answer["source"]:
            feedback[case] = "проверьте источник" if ru else "check source"
        else:
            feedback[case] = "OK"
    return feedback


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lang", choices=["ru", "en"], default="en")
    parser.add_argument("--mode", choices=forget.MODES, default="marker")
    parser.add_argument("--reextract", action="store_true",
                        help="compare processing versions with customer event order")
    view = parser.add_mutually_exclusive_group()
    view.add_argument(
        "--check",
        action="store_true",
        help="grade six guesses without revealing the answers",
    )
    view.add_argument("--json", action="store_true")
    args = parser.parse_args()
    if args.check and args.mode != "marker":
        parser.error("--check requires --mode marker")
    ru = args.lang == "ru"
    if args.reextract:
        if args.check or args.mode != "marker":
            parser.error("--reextract requires --mode marker, without --check")
        runs = compare_reextraction()
        if args.json:
            print(json.dumps(runs, indent=2))
        else:
            print("Заказ № 163 · по версии · по журналу" if ru
                  else "Order 163 · by version · by log")
            for delivery, pair in runs.items():
                print(f"{delivery:10} · {pair['version']['order_163']} · {pair['log']['order_163']}")
        return
    result = run(args.mode)
    if args.json:
        print(json.dumps(result, indent=2))
    elif args.check:
        try:
            line = input(
                "P35–P40 (формат/источник): " if ru else "P35–P40 (format/source): "
            )
            for case, message in check(result["answers"], line, ru).items():
                print(case, message)
        except (ValueError, EOFError) as error:
            parser.error(str(error) or "P35–P40?")
    else:
        for case, answer in result["answers"].items():
            route = " → ".join(step["key"] for step in answer["path"])
            value = (
                f"{answer['format']} [{answer['source']}]"
                if answer["format"]
                else ("уточнить" if ru else "ask")
            )
            print(f"{case} {value} · {route}")
        print(f"{args.mode} · replay_rows={result['replay_rows']}")


if __name__ == "__main__":
    main()
