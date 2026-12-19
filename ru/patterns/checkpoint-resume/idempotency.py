"""R18–R21. Fencing and idempotent catalog writes. Python 3.12+."""

import argparse
import json
import sqlite3
from contextlib import closing

from experiment import DEFAULT_DATA
from fence import acquire, advance

POLICIES = ("fenced", "key", "combined")
CASES = ("R18", "R19", "R20", "R21")


def requests(intent, case):
    # W1's old messages can arrive even after W2 or W3 has taken over.
    w1 = acquire("W1", 0)
    w2 = acquire("W2", 10, w1)
    w3 = acquire("W3", 20, w2)
    original = (intent["operation"], intent["payload"])
    changed = dict(intent["payload"], edition=4)
    next_order = ("CAT-418", changed)
    return [(w2, *original)] + {
        "R18": [(w2, *original)],
        "R19": [(w2, original[0], changed), (w2, *original)],
        "R20": [(w1, *original), (w1, *next_order)],
        "R21": [(w3, *original), (w2, *next_order), (w3, *next_order)],
    }[case]


def setup(db, sku, policy):
    # One caller, one operation type. A history row is also its own receipt.
    with db:
        db.execute("CREATE TABLE fence (sku TEXT PRIMARY KEY, floor INTEGER NOT NULL)")
        db.execute("INSERT INTO fence VALUES (?, 41)", (sku,))
        db.execute("""
            CREATE TABLE history (
                id INTEGER PRIMARY KEY, operation TEXT NOT NULL,
                payload TEXT NOT NULL, worker TEXT NOT NULL, token INTEGER NOT NULL
            )
        """)
        if policy != "fenced":
            db.execute("CREATE UNIQUE INDEX by_key ON history(operation)")


def submit(db, policy, lease, key, payload):
    if policy not in POLICIES:
        raise ValueError(policy)
    body = json.dumps(payload, sort_keys=True)
    with db:
        db.execute("BEGIN IMMEDIATE")
        if policy != "key":
            if not advance(db, payload["sku"], lease.token):
                return "stale", None
        if policy != "fenced":
            sql = """SELECT id, payload FROM history
                     WHERE operation=?"""
            prior = db.execute(sql, (key,)).fetchone()
            if prior:
                row, saved = prior
                if saved != body:
                    return "conflict", None
                return "replay", f"K{row}"
        row = db.execute(
            "INSERT INTO history(operation, payload, worker, token) VALUES (?, ?, ?, ?)",
            (key, body, lease.worker, lease.token),
        ).lastrowid
    return "created", f"K{row}"


def run(db, policy, intent, case):
    sku = intent["payload"]["sku"]
    setup(db, sku, policy)

    def floor():
        if policy != "key":
            sql = "SELECT floor FROM fence WHERE sku=?"
            return db.execute(sql, (sku,)).fetchone()[0]
        return None

    events = []
    for lease, key, payload in requests(intent, case):
        before = floor()
        status, receipt = submit(db, policy, lease, key, payload)
        events.append(
            dict(
                worker=lease.worker,
                token=lease.token,
                key=key,
                payload=payload,
                before=before,
                after=floor(),
                status=status,
                receipt=receipt,
            )
        )
    history = [
        dict(
            receipt=f"K{row}",
            key=key,
            payload=json.loads(body),
            worker=worker,
            token=token,
        )
        for row, key, body, worker, token in db.execute(
            "SELECT id, operation, payload, worker, token FROM history ORDER BY id"
        )
    ]
    return {"events": events, "history": history}


def compare(case):
    intent = json.loads(DEFAULT_DATA.read_text(encoding="utf-8"))["intent"]
    results = {}
    for policy in POLICIES:
        with closing(sqlite3.connect(":memory:")) as db:
            results[policy] = run(db, policy, intent, case)
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASES)
    parser.add_argument("--lang", choices=("en", "ru"), default="en")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    results = {case: compare(case) for case in ([args.case] if args.case else CASES)}
    if args.json:
        print(json.dumps(results, ensure_ascii=False, indent=2))
        return
    ru = args.lang == "ru"
    for case, policies in results.items():
        for policy, report in policies.items():
            print(case, policy)
            for e in report["events"]:
                print(
                    f"  {e['worker']}/{e['token']} · {e['key']} v{e['payload']['edition']} · "
                    f"{e['before'] or '—'} → {e['after'] or '—'} · "
                    f"{e['status']} {e['receipt'] or '—'}"
                )
            print(
                "  " + ("Строк в истории" if ru else "History rows"),
                len(report["history"]),
            )


if __name__ == "__main__":
    main()
