"""Reproduce a lost update with two SQLite connections. Python 3.12+, offline."""

import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

DATA = Path(__file__).with_suffix(".json")


def read(db, client):
    row = db.execute(
        "SELECT version, payload FROM profiles WHERE client = ?", (client,)
    ).fetchone()
    if row is None:
        raise KeyError(client)
    return {"version": row[0], "fields": json.loads(row[1])}


def write(db, client, base, field, entry, checked):
    fields = {**base["fields"], field: entry}
    payload = json.dumps(fields, sort_keys=True)
    if checked:
        result = db.execute(
            "UPDATE profiles SET payload = ?, "
            "version = version + 1 "
            "WHERE client = ? AND version = ?",
            (payload, client, base["version"]),
        )
    else:
        result = db.execute(
            "UPDATE profiles SET payload = ?, version = version + 1 WHERE client = ?",
            (payload, client),
        )
    return result.rowcount


def apply(db, client, base, field, entry, checked):
    rows = [write(db, client, base, field, entry, checked)]
    if rows[0] == 1:
        return "saved", rows
    current = read(db, client)
    # Only the two independent fields in this exercise can be combined.
    if current["fields"][field] != base["fields"][field]:
        return "clarify", rows
    rows.append(write(db, client, current, field, entry, checked=True))
    return ("merged" if rows[1] == 1 else "stop"), rows


def replay(data, case_id, checked):
    client = data["client"]
    initial = data["initial"]
    case = data["cases"][case_id]
    with TemporaryDirectory() as folder:
        path = Path(folder) / "profiles.sqlite"
        with (
            closing(sqlite3.connect(path, autocommit=True)) as a,
            closing(sqlite3.connect(path, autocommit=True)) as b,
        ):
            a.execute(
                "CREATE TABLE profiles (client TEXT PRIMARY KEY, "
                "version INTEGER NOT NULL, payload TEXT NOT NULL)"
            )
            a.execute(
                "INSERT INTO profiles VALUES (?, ?, ?)",
                (client, initial["version"], json.dumps(initial["fields"])),
            )
            # Both reads finish before either assistant writes.
            dbs = {"A": a, "B": b}
            bases = {who: read(db, client) for who, db in dbs.items()}
            steps = []
            for who in case["sequence"]:
                source = case[who]
                change = data["changes"][source]
                entry = {"value": change["value"], "source": source}
                base = bases[who]
                status, rows = apply(
                    dbs[who], client, base, change["field"], entry, checked
                )
                steps.append(
                    dict(
                        assistant=who,
                        source=source,
                        version=base["version"],
                        rows=rows,
                        status=status,
                    )
                )
        # A new reader sees what actually survived both writes.
        with closing(sqlite3.connect(path, autocommit=True)) as reader:
            profile = read(reader, client)
    ready = all(step["status"] in ("saved", "merged") for step in steps)
    return {"steps": steps, "profile": profile, "release": ready}


def main():
    data = json.loads(DATA.read_text(encoding="utf-8"))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=data["cases"])
    parser.add_argument("--lang", choices=["ru", "en"], default="en")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    cases = [args.case] if args.case else data["cases"]
    results = {
        key: {
            mode: replay(data, key, mode == "checked") for mode in ("blind", "checked")
        }
        for key in cases
    }
    if args.json:
        print(json.dumps(results, indent=2))
        return
    ru = args.lang == "ru"
    labels = {
        "saved": "записано",
        "merged": "объединено",
        "clarify": "уточнить",
        "stop": "стоп",
    }
    for key, runs in results.items():
        print(key, data["order"])
        for mode, run in runs.items():
            print(" ", mode)
            for s in run["steps"]:
                status = labels[s["status"]] if ru else s["status"]
                print(
                    f"    {s['assistant']} [{s['source']}] v{s['version']} · rows={s['rows']} · {status}"
                )
            p = run["profile"]
            values = ", ".join(
                f"{e['value']} [{e['source']}]" for e in p["fields"].values()
            )
            action = (
                ("выдать" if ru else "release")
                if run["release"]
                else ("отложить" if ru else "hold")
            )
            print(f"    v{p['version']} · {values} · {action}")


if __name__ == "__main__":
    main()
