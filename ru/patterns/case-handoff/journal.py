"""Replay ticket ОБ-73 from the missing acknowledgement to the check of file F52."""

import argparse
from contextlib import closing
import json
import sqlite3

import attachment
import handback
import timeout
from experiment import DEFAULT_DATA, Ticket

CASES = ("H18", "H20", "H21", "H22")
DATA = json.loads(DEFAULT_DATA.read_text(encoding="utf-8"))


def replay(case, data=DATA):
    """Each yielded row contains only what is known at that step."""
    if case not in CASES:
        raise ValueError(case)
    ticket = Ticket(data, "handoff")
    ref = data["ticket"]
    ticket.advance("amend")
    ticket.advance("request")
    evidence = {}
    step = 0

    def row(event, observation, owner, action):
        nonlocal step
        step += 1
        view = ticket.journal[-1]
        return dict(step=step, ticket=ref, event=event, observation=observation,
                    owner=owner, source=view["source"], rev=view["rev"],
                    evidence=dict(evidence), action=action)

    with closing(sqlite3.connect(":memory:")) as db:
        timeout.setup(db, ref, single_reply=True)
        # H11: acceptance commits before the timeout, but no notification arrives.
        with db:
            if not timeout.accept(db, ref, "T1", "A"):
                raise RuntimeError("T1 not accepted")
        ticket.advance("accept")
        yield row("timeout", "T1", None, "read_owner")
        owners = timeout.owners(db, ref)
        if owners != ["A"]:
            raise RuntimeError("Unresolved handoff")
        actor = owners[0]
        yield row("read", "T1", actor, "inspect")
        ticket.advance("inspect")
        finding = ticket.finding
        evidence.update(record=finding["record"], adjustment=finding["adjustment"])
        yield row("inspect", finding["record"], actor, "collect")
        messages = handback.CASES["H16"]
        number, page = messages["waybill"], messages["signed_page"]
        evidence["waybill"] = number["value"]
        yield row(number["source"], number["value"], actor, "collect")
        evidence["file"] = page["file"]
        yield row(page["source"], page["file"], actor, "return")

        with db:
            updated = db.execute(
                "UPDATE offers SET state='returned' WHERE ticket=? AND ref='T1' "
                "AND actor=? AND state='accepted'", (ref, actor)
            )
            if updated.rowcount != 1:
                raise RuntimeError("Return not accepted")
            packet = handback.accept_return(ticket, messages, "with_results", journal=False)
            if timeout.owners(db, ref) != [packet["owner"]] or packet["asked"]:
                raise RuntimeError("Incomplete handback")
        owner = packet["owner"]
        file_id = packet["known"]["signed_page"]["file"]
        yield row("returned", file_id, owner, "open")

    for event, observation, action in attachment.steps(attachment.CASES[case], "inspect"):
        yield row(event, observation, owner, action)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASES, default="H20")
    parser.add_argument("--step", type=int, help="Stop after this row")
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--json", action="store_true")
    output.add_argument("--bundle", action="store_true")
    args = parser.parse_args()
    if args.bundle:
        print(json.dumps({key: list(replay(key)) for key in CASES}, ensure_ascii=False))
        return
    rows = []
    with closing(replay(args.case)) as events:
        for item in events:
            rows.append(item)
            if item["step"] == args.step:
                break
    if args.step is not None and args.step != len(rows):
        parser.error(f"Choose a step from 1 to {len(rows)}")
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return
    for r in rows:
        facts = " ".join(map(str, r["evidence"].values()))
        print(r["step"], r["ticket"], r["event"], r["observation"],
              r["owner"] or "?", r["source"], facts, "->", r["action"])


if __name__ == "__main__":
    main()
