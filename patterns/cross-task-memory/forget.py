"""Can an old copy restore a forgotten default? Python 3.12+, offline."""

import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from concurrent_updates import DATA, replay

MODES = ("db_only", "cache_only", "both", "marker")
CASES = ("P21", "P22", "P23", "P24", "P25")
TARGET = ("north", "format")


def store(db, cache, key, version, value, source):
    """The producer assigns the version before delivery, including on deletion."""
    result = db.execute(
        """INSERT INTO prefs (client, field, version, value, source)
           VALUES (?, ?, ?, ?, ?)
           ON CONFLICT(client, field) DO UPDATE SET
               version = excluded.version,
               value = excluded.value,
               source = excluded.source
           WHERE excluded.version > prefs.version""",
        (*key, version, value, source),
    )
    if result.rowcount:
        cache.pop(key, None)
    return result.rowcount


def forget(db, cache, key, version, mode):
    if mode == "marker":
        return store(db, cache, key, version, None, None)
    if mode not in MODES:
        raise ValueError(mode)
    rows = 0
    if mode in ("db_only", "both"):
        rows = db.execute(
            "DELETE FROM prefs WHERE client = ? AND field = ?", key
        ).rowcount
    if mode in ("cache_only", "both"):
        cache.pop(key, None)
    return rows


def saved(db, key):
    row = db.execute(
        "SELECT version, value, source FROM prefs WHERE client = ? AND field = ?",
        key,
    ).fetchone()
    if row is None:
        return None
    return dict(zip(("version", "value", "source"), row))


def lookup(db, cache, key):
    if key in cache:
        return cache[key], "cache"
    row = saved(db, key)
    if row is None or row["value"] is None:
        return None, "SQLite"
    cache[key] = row
    return row, "SQLite"


def run(path, profile, mode):
    cache = {}
    version = profile["version"]
    steps = {}
    with closing(sqlite3.connect(path, autocommit=True)) as db:
        db.execute("""CREATE TABLE prefs (
            client TEXT, field TEXT, version INTEGER NOT NULL,
            value TEXT, source TEXT, PRIMARY KEY (client, field)
        )""")
        for field, entry in profile["fields"].items():
            key = (TARGET[0], field)
            store(db, cache, key, version, entry["value"], entry["source"])
            lookup(db, cache, key)
        store(db, cache, ("south", "format"), 1, "CSV", "S3")
        # A copy is already queued before the customer asks us to forget.
        queued = saved(db, TARGET)
        rows = forget(db, cache, TARGET, version + 1, mode)
        steps["P21"] = observe(db, cache, rows)

    # Reopen the store with an empty process cache.
    cache = {}
    with closing(sqlite3.connect(path, autocommit=True)) as db:
        steps["P22"] = observe(db, cache, None)
        rows = store(db, cache, TARGET, **queued)
        steps["P23"] = observe(db, cache, rows)
        rows = store(db, cache, TARGET, version + 2, "XLSX", "S11")
        steps["P24"] = observe(db, cache, rows)
        rows = store(db, cache, TARGET, **queued)
        steps["P25"] = observe(db, cache, rows)
    return steps


def observe(db, cache, rows):
    answer, origin = lookup(db, cache, TARGET)
    return {
        "rows": rows,
        "origin": origin,
        "answer": answer,
        "stored": saved(db, TARGET),
        "sort": saved(db, ("north", "sort")),
        "south": saved(db, ("south", "format")),
    }


def compare():
    data = json.loads(DATA.read_text(encoding="utf-8"))
    profile = replay(data, "P18", checked=True)["profile"]
    with TemporaryDirectory() as folder:
        return {
            mode: run(Path(folder) / f"{mode}.sqlite", profile, mode) for mode in MODES
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASES)
    parser.add_argument("--lang", choices=["ru", "en"], default="en")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    runs = compare()
    cases = [args.case] if args.case else CASES
    results = {case: {mode: run[case] for mode, run in runs.items()} for case in cases}
    if args.json:
        print(json.dumps(results, indent=2))
        return
    ru = args.lang == "ru"
    for case, modes in results.items():
        print(case)
        for mode, step in modes.items():
            entry = step["answer"]
            answer = (
                f"{entry['value']} [{entry['source']}]"
                if entry
                else ("уточнить" if ru else "ask")
            )
            stored = step["stored"]
            version = "-" if stored is None else f"v{stored['version']}"
            rows = "-" if step["rows"] is None else step["rows"]
            print(
                f"  {mode:10} db={version:3} rows={rows} · {step['origin']} → {answer}"
            )


if __name__ == "__main__":
    main()
