"""R14–R17. A paused worker resumes after its lease expires. Python 3.12+."""

import argparse
import json
import sqlite3
from contextlib import closing
from dataclasses import asdict, dataclass

from experiment import DEFAULT_DATA

# Arrival order at the catalog after the coordinator has issued W2's lease.
ORDERS = {
    "R14": ("W2", "W1"),
    "R15": ("W1", "W2"),
    "R16": ("W1", "W2"),  # Register the fence before either request arrives.
    "R17": ("W2", "W1", "W2"),  # Redeliver W2's original request.
}


@dataclass(frozen=True)
class Lease:
    worker: str
    token: int
    start: int
    end: int


def acquire(worker, now, previous=None):
    # One serialized issuer for FLT-42. The clock is simulated.
    if previous and now < previous.end:
        raise ValueError("lease still active")
    return Lease(worker, previous.token + 1 if previous else 41, now, now + 10)


def advance(db, sku, token):
    sql = """
        UPDATE fence SET floor=?
        WHERE sku=? AND floor<=?
    """
    cursor = db.execute(sql, (token, sku, token))
    return cursor.rowcount == 1


def append(db, intent, lease, fenced):
    sku = intent["payload"]["sku"]
    with db:
        if fenced and not advance(db, sku, lease.token):
            return None
        args = (
            intent["operation"],
            sku,
            json.dumps(intent["payload"]),
            lease.worker,
            lease.token,
        )
        row = db.execute(
            "INSERT INTO history VALUES (?, 'A2', ?, ?, ?, ?)", args
        ).lastrowid
    return f"K{row}"


def run(db, intent, case, fenced):
    sku = intent["payload"]["sku"]
    db.executescript("""
        CREATE TABLE fence (sku TEXT PRIMARY KEY, floor INTEGER NOT NULL);
        CREATE TABLE history (operation, attempt, sku, payload, worker, token);
    """)
    old = acquire("W1", 0)
    if fenced:
        with db:
            db.execute("INSERT INTO fence VALUES (?, ?)", (sku, old.token))

    # W1 passed its local check at +9s and paused just before the call.
    checked_at = 9
    if not old.start <= checked_at < old.end:
        raise ValueError("W1 cannot prepare the request")
    new = acquire("W2", 10, old)
    leases = {"W1": old, "W2": new}
    checkpoint = dict(attempt="A2", owner=new.worker, token=new.token, receipt=None)

    def floor():
        if not fenced:
            return None
        sql = "SELECT floor FROM fence WHERE sku=?"
        return db.execute(sql, (sku,)).fetchone()[0]

    events = []
    if fenced and case == "R16":
        before = floor()
        with db:
            if not advance(db, sku, new.token):
                raise ValueError("handoff failed")
        events.append(
            dict(
                at_s=new.start,
                worker=new.worker,
                token=new.token,
                before=before,
                after=floor(),
                reply="register",
            )
        )

    for second, name in enumerate(ORDERS[case], start=11):
        lease = leases[name]  # Each request keeps the token it started with.
        before = floor()
        reply = append(db, intent, lease, fenced)
        if (
            reply
            and checkpoint["owner"] == name
            and checkpoint["token"] == lease.token
            and lease.start <= second < lease.end
            and not checkpoint["receipt"]
        ):
            checkpoint["receipt"] = reply
        events.append(
            dict(
                at_s=second,
                worker=name,
                token=lease.token,
                before=before,
                after=floor(),
                reply=reply or "stale",
            )
        )

    history = [
        dict(
            row=f"K{i}",
            operation=op,
            attempt=a,
            payload=json.loads(payload),
            worker=w,
            token=t,
        )
        for i, op, a, payload, w, t in db.execute(
            "SELECT rowid, operation, attempt, payload, worker, token FROM history ORDER BY rowid"
        )
    ]
    return {
        "leases": {name: asdict(lease) for name, lease in leases.items()},
        "checked_at": checked_at,
        "events": events,
        "checkpoint": checkpoint,
        "history": history,
        "duplicates": max(0, len(history) - 1),
    }


def compare(case):
    intent = json.loads(DEFAULT_DATA.read_text(encoding="utf-8"))["intent"]
    results = {}
    for policy in ("lease", "fenced"):
        with closing(sqlite3.connect(":memory:")) as db:
            results[policy] = run(db, intent, case, policy == "fenced")
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=ORDERS)
    parser.add_argument("--lang", choices=("en", "ru"), default="en")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    results = {case: compare(case) for case in ([args.case] if args.case else ORDERS)}
    if args.json:
        print(json.dumps(results, indent=2, ensure_ascii=False))
        return
    ru = args.lang == "ru"
    for case, policies in results.items():
        for policy, result in policies.items():
            print(case, policy)
            for event in result["events"]:
                print(
                    f"  +{event['at_s']}s {event['worker']} · {event['token']} · "
                    f"{event['before'] or '—'} → {event['after'] or '—'} · {event['reply']}"
                )
            print(
                "  " + ("Квитанция" if ru else "Receipt"),
                result["checkpoint"]["receipt"],
                "·",
                "строк" if ru else "rows",
                len(result["history"]),
                "·",
                "дублей" if ru else "duplicates",
                result["duplicates"],
            )


if __name__ == "__main__":
    main()
