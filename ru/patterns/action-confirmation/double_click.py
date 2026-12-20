"""B36–B38. Two approvals for one card and two SQLite connections."""

import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory

from experiment import DEFAULT_DATA, Session

DATA = json.loads(DEFAULT_DATA.read_text(encoding="utf-8"))
CLICKS = ("M16", "M17")


def setup(db):
    db.row_factory = sqlite3.Row
    db.executescript("""
        CREATE TABLE booking(
            id TEXT PRIMARY KEY, owner TEXT, date TEXT, version INTEGER
        );
        CREATE TABLE moves(
            booking TEXT, proposal TEXT, source TEXT, actor TEXT,
            old_date TEXT, new_date TEXT, old_version INTEGER, new_version INTEGER
        );
    """)
    with db:
        db.execute("INSERT INTO booking VALUES (:id, :owner, :date, :version)",
                   DATA["booking"])


def read(db):
    db.row_factory = sqlite3.Row
    return dict(db.execute("SELECT * FROM booking WHERE id = ?",
                           (DATA["booking"]["id"],)).fetchone())


def prepare(db, click):
    # One fixed, trusted card. Both workers read before either writes.
    session = Session(DATA["booking"], "bound")
    session.offer(DATA["events"]["offer15"])
    if session.decide(click) != "confirmed":
        raise ValueError("Expected the owner's confirmation of P1")
    card = session.approval["binding"]
    snapshot = read(db)
    if snapshot != DATA["booking"]:
        raise ValueError("The booking has already changed")
    return {**card, "actor": session.approval["actor"], "source": click["id"]}


def apply(db, request, guarded):
    sql = """UPDATE booking
             SET date = :to_date, version = version + 1
             WHERE id = :booking AND owner = :actor"""
    if guarded:
        sql += """ AND version = :base_version
                   AND date = :from_date"""
    with db:
        db.execute("BEGIN IMMEDIATE")
        before = read(db)
        changed = db.execute(sql, request).rowcount
        after = read(db)
        if changed == 1:
            db.execute("INSERT INTO moves VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (
                request["booking"], request["id"], request["source"], request["actor"],
                before["date"], after["date"], before["version"], after["version"],
            ))
    return {"source": request["source"], "rows": changed, "version": after["version"]}


def run(guarded, reverse=False, case="B36"):
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "booking.sqlite"
        with closing(sqlite3.connect(path)) as a, closing(sqlite3.connect(path)) as b:
            setup(a)
            jobs = [(db, prepare(db, {**DATA["events"]["yes15"], "id": key}))
                    for db, key in zip((a, b), CLICKS)]
            if reverse:
                jobs.reverse()
            if case == "B37":
                # Another channel independently chose the same destination.
                with a:
                    a.execute("UPDATE booking SET date = ?, version = version + 1 "
                              "WHERE id = ?", (DATA["events"]["offer15"]["date"],
                                               DATA["booking"]["id"]))
            attempts = []
            for db, job in jobs:
                if case == "B38" and attempts:
                    # A new, independent request restores the original date.
                    with a:
                        a.execute("UPDATE booking SET date = ?, version = version + 1 "
                                  "WHERE id = ?", (DATA["booking"]["date"], DATA["booking"]["id"]))
                attempts.append(apply(db, job, guarded))
        with closing(sqlite3.connect(path)) as audit:
            booking = read(audit)
            moves = [dict(r) for r in audit.execute("SELECT * FROM moves ORDER BY rowid")]
    return {"attempts": attempts, "booking": booking, "moves": moves}


def compare(reverse=False, case="B36"):
    return {"case": case, "reverse": reverse,
            "blind": run(False, reverse, case),
            "guarded": run(True, reverse, case)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=("B36", "B37", "B38"), default="B36")
    parser.add_argument("--reverse", action="store_true")
    parser.add_argument("--lang", choices=("ru", "en"), default="en")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--json", action="store_true")
    mode.add_argument("--bundle", action="store_true")
    args = parser.parse_args()
    if args.bundle:
        print(json.dumps([compare(rev, case) for case in ("B36", "B37", "B38")
                          for rev in (False, True)]))
        return
    result = compare(args.reverse, args.case)
    if args.json:
        print(json.dumps(result, indent=2))
        return
    ru = args.lang == "ru"
    print(args.case, "BR-204 · P1 · v7")
    for policy in ("blind", "guarded"):
        row = result[policy]
        booking = row["booking"]
        count = "переносов помощника" if ru else "assistant moves"
        print(f'{policy}: {booking["date"]} · v{booking["version"]} · {count}={len(row["moves"])}')
        for attempt in row["attempts"]:
            print(f'  {attempt["source"]} rows={attempt["rows"]} v{attempt["version"]}')
        for move in row["moves"]:
            print(f'  {move["proposal"]} / {move["source"]} · {move["old_date"]} → {move["new_date"]}')


if __name__ == "__main__":
    main()
