"""H8–H10. A correction arrives during an invoice check. Python 3.12+, offline."""

import argparse
import json
from pathlib import Path

from experiment import DEFAULT_DATA, Ticket, check_line

CASES = Path(__file__).with_suffix(".json")


def run(data, amend, policy, limit):
    if policy not in ("reuse", "reconsult") or limit not in (1, 2):
        raise ValueError("Choose reuse or reconsult and a limit of 1 or 2")
    ticket = Ticket(data, mode="consult")
    ticket.advance("request")
    ticket.advance("accept")
    findings = []
    attempts = []
    while len(findings) < limit:
        # Capture the question before work starts. A later message cannot edit it.
        question = ticket.inboxes["specialist"][-1].copy()
        if amend and not findings:
            ticket.advance("amend")
        finding = check_line(data["lines"], question)
        findings.append(finding)

        if policy == "reuse":
            # Deliberate bug: attach old evidence to the current question.
            ticket.finding = {**finding, **ticket.journal[-1]}
        else:
            ticket.finding = finding
        ticket.advance("send_support")
        status = ticket.trace[-1]["status"]
        attempts.append(status)
        if status != "stale" or policy != "reconsult":
            break
    return {
        "owner": ticket.owner,
        "ticket_rev": ticket.journal[-1]["rev"],
        "findings": findings,
        "consultations": len(findings),
        "attempts": attempts,
        "status": "needs_review" if status == "stale" else status,
        "outbox": ticket.outbox,
    }


def grade(result, expected):
    if len(result["outbox"]) != 1:
        return None
    reply = result["outbox"][0]
    finding = result["findings"][-1]
    return {
        "sender": reply["actor"] == result["owner"] == "support",
        "amount": reply["adjustment"] == expected["adjustment"],
        "record": reply["record"] == expected["record"],
        "question": all(
            reply[k] == finding[k] == expected[k] for k in ("rev", "source", "line")
        ),
    }


def compare(data, cases, limit=2):
    results = {}
    for case_id, case in cases.items():
        lines = data["lines"].copy()
        if "carry_record" in case:
            lines["carry"] = {**lines["carry"], **case["carry_record"]}
        results[case_id] = {}
        for policy in ("reuse", "reconsult"):
            result = run({**data, "lines": lines}, case["amend"], policy, limit)
            result["score"] = grade(result, case["expected"])
            results[case_id][policy] = result
    return results


def main():
    data = json.loads(DEFAULT_DATA.read_text(encoding="utf-8"))
    cases = json.loads(CASES.read_text(encoding="utf-8"))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=cases)
    parser.add_argument("--limit", type=int, choices=(1, 2), default=2)
    parser.add_argument("--lang", choices=("ru", "en"), default="en")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    if args.case:
        cases = {args.case: cases[args.case]}
    results = compare(data, cases, args.limit)
    if args.json:
        print(json.dumps(results, ensure_ascii=False, indent=2))
        return
    ru = args.lang == "ru"
    for case_id, runs in results.items():
        print(case_id)
        for policy, result in runs.items():
            steps = " → ".join(result["attempts"])
            print(f"  {policy} · {result['consultations']} · {steps}")
            for f in result["findings"]:
                print(
                    f"    v{f['rev']} · {f['source']} · {f['record']} · {f['adjustment']} ₽"
                )
            if result["outbox"]:
                reply = result["outbox"][0]
                mark = (
                    "OK"
                    if all(result["score"].values())
                    else ("ошибка" if ru else "wrong")
                )
                print(
                    "    Ответ" if ru else "    Reply",
                    f"{reply['source']} · {reply['record']} · {reply['adjustment']} ₽ · {mark}",
                )
            else:
                print("    Ответов нет" if ru else "    No reply", result["status"])


if __name__ == "__main__":
    main()
