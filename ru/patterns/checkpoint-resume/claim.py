"""R11–R13. Two workers, one rejected attempt and a shared SQLite checkpoint."""

import argparse
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier, Lock

from experiment import DEFAULT_DATA, Catalog, lookup, recovery_action


def claim(db, worker, operation, payload, atomic):
    sql = """
        UPDATE checkpoint
        SET attempt='A2', phase='claimed', owner=?
        WHERE operation=? AND payload=?
    """
    if atomic:
        sql += " AND attempt='A1' AND phase='pending'"
    args = (worker, operation, payload)
    with db:
        changed = db.execute(sql, args).rowcount
    return changed


def run(path, intent, atomic, before_send=False, unknown=False):
    catalog = Catalog()
    if unknown:
        catalog.apply(intent, "A1")  # K1 exists, but the receipt is still hidden.
    else:
        catalog.reject(intent, "A1")
        catalog.publish()

    with closing(sqlite3.connect(path)) as db, db:
        db.execute("""
            CREATE TABLE checkpoint (
                operation TEXT PRIMARY KEY, payload TEXT, attempt TEXT,
                phase TEXT, owner TEXT, receipt TEXT
            )
        """)
        db.execute(
            "INSERT INTO checkpoint VALUES (?, ?, 'A1', 'pending', NULL, NULL)",
            (intent["operation"], json.dumps(intent["payload"], sort_keys=True)),
        )

    gate = Barrier(2, timeout=10)
    service = Lock()

    def recover(worker):
        with closing(sqlite3.connect(path)) as db:
            op, payload, attempt, phase = db.execute(
                "SELECT operation, payload, attempt, phase FROM checkpoint"
            ).fetchone()
            request = {"operation": op, "payload": json.loads(payload)}
            status, _ = lookup(catalog.journal, request, attempt)
            decision = recovery_action("reconcile", status)
            gate.wait()  # Both workers have read A1 before either changes it.
            changed = None
            if phase == "pending" and attempt == "A1" and decision == "retry":
                changed = claim(db, worker, op, payload, atomic)
            gate.wait()  # Both transactions have finished before any send.

            reply = saved = None
            sent = changed == 1 and not before_send
            if sent:
                # Serialize the toy catalog's individual calls, never the claims.
                with service:
                    reply = catalog.apply(request, "A2")
                with db:
                    saved = db.execute(
                        """UPDATE checkpoint SET phase='done', receipt=?
                           WHERE operation=? AND payload=? AND owner=?
                           AND attempt='A2' AND phase='claimed'""",
                        (reply, op, payload, worker),
                    ).rowcount
            return {
                "read": attempt,
                "status": status,
                "decision": decision,
                "changed": changed,
                "sent": sent,
                "reply": reply,
                "saved": saved,
            }

    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = {name: pool.submit(recover, name) for name in ("W1", "W2")}
        workers = {name: job.result() for name, job in jobs.items()}

    with closing(sqlite3.connect(path)) as db:
        db.row_factory = sqlite3.Row
        checkpoint = dict(db.execute("SELECT * FROM checkpoint").fetchone())
        checkpoint["payload"] = json.loads(checkpoint["payload"])

    # Only the evaluator inspects the history and publishes the A2 receipts.
    sends = sum(w["sent"] for w in workers.values())
    if sends:
        catalog.publish()
    return {
        "workers": workers,
        "checkpoint": checkpoint,
        "sends": sends,
        "history": catalog.rows,
        "duplicates": max(0, len(catalog.rows) - 1),
        "a2_status": lookup(catalog.journal, intent, "A2")[0] if sends else None,
    }


def compare(before_send=False, unknown=False):
    intent = json.loads(DEFAULT_DATA.read_text(encoding="utf-8"))["intent"]
    with TemporaryDirectory() as folder:
        return {
            policy: run(
                Path(folder) / policy, intent, policy == "atomic", before_send, unknown
            )
            for policy in ("independent", "atomic")
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--before-send", action="store_true", help="Stop before sending A2"
    )
    parser.add_argument(
        "--unknown", action="store_true", help="Hide the receipt for a successful A1"
    )
    parser.add_argument("--lang", choices=("en", "ru"), default="en")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    results = compare(args.before_send, args.unknown)
    if args.json:
        print(json.dumps(results, indent=2, ensure_ascii=False))
        return
    ru = args.lang == "ru"
    for policy, result in results.items():
        print(policy)
        for name, worker in result["workers"].items():
            print(
                f"  {name} · {worker['read']} {worker['status']} · "
                f"UPDATE {worker['changed'] if worker['changed'] is not None else '—'} · "
                f"{worker['reply'] or '—'}"
            )
        cp = result["checkpoint"]
        print(
            "  " + ("Контрольная точка" if ru else "Checkpoint"),
            cp["attempt"],
            cp["phase"],
            cp["owner"] or "—",
            cp["receipt"] or "—",
        )
        print(
            "  " + ("Отправок A2" if ru else "A2 sends"),
            result["sends"],
            "·",
            "дублей" if ru else "duplicates",
            result["duplicates"],
            "·",
            "A2",
            result["a2_status"] or "—",
        )


if __name__ == "__main__":
    main()
