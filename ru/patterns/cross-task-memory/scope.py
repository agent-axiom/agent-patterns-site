"""Where does a picking-sheet preference belong? Python 3.12+, offline."""

import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

DATA = Path(__file__).with_suffix(".json")
LEVELS = {
    "org": ("org",),
    "user": ("user", "org"),
    "order": ("order", "user", "org"),
}


def key(item, level):
    return item["org"], level, item[level]


def save(db, event, mode):
    level = event["scope"]
    if level not in LEVELS["order"]:
        raise ValueError(level)
    if level not in LEVELS[mode]:
        # A coarser store assigns the request to its most specific available key.
        level = LEVELS[mode][0]
    db.execute(
        """INSERT INTO prefs VALUES (?, ?, ?, ?, ?)
           ON CONFLICT(org, level, owner) DO UPDATE SET
               format = excluded.format, source = excluded.source""",
        (*key(event, level), event["format"], event["id"]),
    )


def lookup(db, request, mode):
    path = []
    for level in LEVELS[mode]:
        target = key(request, level)
        path.append(target)
        row = db.execute(
            "SELECT format, source FROM prefs "
            "WHERE org = ? AND level = ? AND owner = ?",
            target,
        ).fetchone()
        if row is not None:
            return row[0], row[1], path
    return None, None, path


def replay(path, steps, mode):
    with closing(sqlite3.connect(path, autocommit=True)) as db:
        db.execute("""CREATE TABLE prefs (
            org TEXT NOT NULL, level TEXT NOT NULL, owner TEXT NOT NULL,
            format TEXT NOT NULL, source TEXT NOT NULL,
            PRIMARY KEY (org, level, owner)
        )""")
    results = {}
    for step in steps:
        # Each new task sees only the records already written to disk.
        with closing(sqlite3.connect(path, autocommit=True)) as db:
            if "scope" in step:
                save(db, step, mode)
            else:
                value, source, visited = lookup(db, step, mode)
                results[step["id"]] = dict(format=value, source=source, path=visited)
    return results


def compare(data):
    with TemporaryDirectory() as folder:
        runs = {
            mode: replay(Path(folder) / f"{mode}.sqlite", data["steps"], mode)
            for mode in LEVELS
        }
    for answers in runs.values():
        for case, answer in answers.items():
            value, source = data["expected"][case]
            answer["format_ok"] = answer["format"] == value
            answer["correct"] = answer["format_ok"] and answer["source"] == source
    return runs


def main():
    data = json.loads(DATA.read_text(encoding="utf-8"))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=data["expected"])
    parser.add_argument("--lang", choices=["ru", "en"], default="en")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    runs = compare(data)
    if args.case:
        runs = {m: {args.case: r[args.case]} for m, r in runs.items()}
    if args.json:
        print(json.dumps(runs, indent=2))
        return
    ru = args.lang == "ru"
    for mode, answers in runs.items():
        print(mode)
        for case, a in answers.items():
            result = (
                f"{a['format']} [{a['source']}]"
                if a["format"]
                else ("уточнить" if ru else "ask")
            )
            mark = "OK" if a["correct"] else ("ошибка" if ru else "wrong")
            route = " → ".join("/".join(k) for k in a["path"])
            print(f"  {case} {result} · {mark}")
            if args.case:
                print(f"    {route}")
        formats = sum(a["format_ok"] for a in answers.values())
        correct = sum(a["correct"] for a in answers.values())
        label = "формат и источник" if ru else "format and source"
        print(
            "  формат" if ru else "  format",
            f"{formats}/{len(answers)} · {label} {correct}/{len(answers)}",
        )


if __name__ == "__main__":
    main()
