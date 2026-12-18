"""H11–H14. Simulate a missing handoff acknowledgement. Python 3.12+, offline."""

import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from experiment import DEFAULT_DATA, Ticket, check_line

# When does the first specialist try to accept the original offer?
CASES = {"H11": "before", "H12": "never", "H13": "between", "H14": "after"}


def setup(db, ticket, single_reply):
    db.execute("""CREATE TABLE offers (
        ticket TEXT, ref TEXT, actor TEXT, state TEXT,
        PRIMARY KEY(ticket, ref)
    )""")
    db.execute("INSERT INTO offers VALUES (?, 'T1', 'A', 'pending')", (ticket,))
    db.execute("""CREATE TABLE outbox (
        ticket TEXT, ref TEXT, actor TEXT, rev INTEGER,
        source TEXT, record TEXT, adjustment INTEGER,
        PRIMARY KEY(ticket, ref)
    )""")
    if single_reply:
        db.execute("CREATE UNIQUE INDEX one_final ON outbox(ticket)")


def accept(db, ticket, ref, actor):
    result = db.execute(
        """UPDATE offers SET state = 'accepted'
           WHERE ticket = ? AND ref = ? AND actor = ? AND state = 'pending'""",
        (ticket, ref, actor),
    )
    return result.rowcount


def replace_pending(db, ticket):
    result = db.execute(
        """UPDATE offers SET ref = 'T2', actor = 'B'
           WHERE ticket = ? AND ref = 'T1'
             AND actor = 'A' AND state = 'pending'""",
        (ticket,),
    )
    return result.rowcount


def owners(db, ticket):
    rows = db.execute(
        "SELECT actor FROM offers WHERE ticket = ? AND state = 'accepted' ORDER BY actor",
        (ticket,),
    )
    return [actor for (actor,) in rows] or ["support"]


def enqueue(db, ticket, ref, actor, finding):
    result = db.execute(
        """INSERT INTO outbox
           SELECT ticket, ref, actor, ?, ?, ?, ? FROM offers
           WHERE ticket = ? AND ref = ? AND actor = ? AND state = 'accepted'
           ON CONFLICT DO NOTHING""",
        (
            finding["rev"],
            finding["source"],
            finding["record"],
            finding["adjustment"],
            ticket,
            ref,
            actor,
        ),
    )
    return result.rowcount


def simulate(data, case, policy, single_reply=False):
    if policy not in ("auto", "checked", "split"):
        raise ValueError(policy)
    timing = CASES[case]
    ticket = data["ticket"]
    dispute = Ticket(data, mode="handoff")
    dispute.amend()  # All workers see the same M2. Only ownership varies.
    view = dispute.journal[-1].copy()
    accepted = []
    trace = []

    with (
        TemporaryDirectory() as folder,
        closing(
            sqlite3.connect(Path(folder) / "case.sqlite", autocommit=True)
        ) as support,
        closing(
            sqlite3.connect(Path(folder) / "case.sqlite", autocommit=True)
        ) as worker,
    ):
        setup(support, ticket, single_reply)

        def take(ref, actor):
            rows = accept(worker, ticket, ref, actor)
            if rows:
                accepted.append((ref, actor))
            trace.append(dict(event="accept", actor=actor, ref=ref, rows=rows))

        if timing == "before":
            take("T1", "A")
        # No acknowledgement has arrived in any schedule.
        trace.append(dict(event="timeout"))
        seen = None if policy == "auto" else owners(support, ticket)
        if seen is not None:
            trace.append(dict(event="read", owners=seen))
        if timing == "between":
            take("T1", "A")

        issued = 0
        if seen is not None and seen != ["support"]:
            trace.append(dict(event="keep", owners=seen))
        elif policy == "checked":
            issued = replace_pending(support, ticket)
            trace.append(dict(event="replace", rows=issued))
            if not issued:
                trace.append(dict(event="reread", owners=owners(support, ticket)))
        else:
            # The unsafe fallback creates an independent offer and leaves T1 live.
            issued = support.execute(
                "INSERT INTO offers VALUES (?, 'T2', 'B', 'pending')", (ticket,)
            ).rowcount
            trace.append(dict(event="add", rows=issued))
        if issued:
            take("T2", "B")
        if timing == "after":
            take("T1", "A")

        findings = [
            (ref, actor, check_line(data["lines"], view)) for ref, actor in accepted
        ]
        for ref, actor, finding in findings:
            written = enqueue(worker, ticket, ref, actor, finding)
            trace.append(dict(event="reply", actor=actor, ref=ref, rows=written))
        support.row_factory = sqlite3.Row
        outbox = [
            dict(r)
            for r in support.execute(
                "SELECT * FROM outbox WHERE ticket = ? ORDER BY rowid", (ticket,)
            )
        ]
        return dict(
            owners=owners(support, ticket),
            checks=len(findings),
            outbox=outbox,
            duplicates=max(0, len(outbox) - 1),
            trace=trace,
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASES)
    parser.add_argument(
        "--unique", action="store_true", help="one final outbox row per ticket"
    )
    parser.add_argument(
        "--split", action="store_true", help="also try a separate read and insert"
    )
    parser.add_argument("--lang", choices=("ru", "en"), default="en")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    data = json.loads(DEFAULT_DATA.read_text(encoding="utf-8"))
    policies = ["auto", "checked"] + (["split"] if args.split else [])
    results = {
        case: {p: simulate(data, case, p, args.unique) for p in policies}
        for case in ([args.case] if args.case else CASES)
    }
    if args.json:
        print(json.dumps(results, ensure_ascii=False, indent=2))
        return
    ru = args.lang == "ru"
    for case, runs in results.items():
        print(case)
        for policy, r in runs.items():
            who = ", ".join(r["owners"])
            counts = (
                f"сверок {r['checks']}, ответов {len(r['outbox'])}, дублей {r['duplicates']}"
                if ru
                else f"checks {r['checks']}, replies {len(r['outbox'])}, duplicates {r['duplicates']}"
            )
            print(f"  {policy:7} {who} · {counts}")
            if args.case:
                for step in r["trace"]:
                    info = " ".join(f"{k}={v}" for k, v in step.items() if k != "event")
                    print(f"    {step['event']} {info}".rstrip())


if __name__ == "__main__":
    main()
