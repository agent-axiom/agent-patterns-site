"""Return a reviewed ticket to support. Run offline with Python 3.12+."""

import argparse
import json

from experiment import DEFAULT_DATA, Ticket, check_line

REQUIRED = ("waybill", "signed_page")
NUMBER = {"source": "M3", "value": "Н-52"}
PAGE = {"source": "M4", "file": "F52"}
# Supplementary evidence in the specialist's conversation, not invoice edits.
CASES = {
    "H15": {"waybill": NUMBER},
    "H16": {"waybill": NUMBER, "signed_page": PAGE},
    "H17": {},
}


def accept_return(ticket, messages, policy, journal):
    """Support accepts the return and reads the current dispute in both runs."""
    if ticket.owner != "specialist" or ticket.phase != "accepted" or ticket.outbox:
        raise ValueError("Expected an open ticket with the specialist")
    view = ticket.journal[-1]
    packet = {}
    if policy == "with_results":
        packet = {"finding": ticket.finding, "evidence": messages.copy()}
    elif policy != "forward":
        raise ValueError(policy)

    ticket.owner = "support"
    ticket.phase = "returned"
    ticket.inboxes["support"] = list(ticket.journal)
    ticket.finding = packet.get("finding")
    known = messages.copy() if journal else {}
    known.update(packet.get("evidence", {}))
    # A missing or obsolete finding costs another internal check.
    recheck = not ticket.finding or any(
        ticket.finding[key] != view[key] for key in ("rev", "source", "line")
    )
    if recheck:
        ticket.finding = check_line(ticket.data["lines"], view)

    asked = [item for item in REQUIRED if item not in known]
    return {
        "owner": ticket.owner,
        "finding": ticket.finding,
        "rechecks": int(recheck),
        "known": known,
        "asked": asked,
    }


def score(asked, provided):
    request = set(asked)
    supplied = set(provided)
    missing = set(REQUIRED) - supplied
    return {
        "repeated": sorted(request & supplied),
        "new": sorted(request & missing),
        "missed": sorted(missing - request),
    }


def compare(data, messages, journal=False):
    steps = next(s["steps"] for s in data["scenarios"] if s["id"] == "H4")
    results = {}
    for policy in ("forward", "with_results"):
        ticket = Ticket(data, mode="handoff")
        for action in steps[: steps.index("send")]:
            ticket.advance(action)
        result = accept_return(ticket, messages, policy, journal)
        result.update(score(result["asked"], messages))
        results[policy] = result
    return results


def display(results, lang):
    ru = lang == "ru"
    names = {
        "waybill": "номер накладной" if ru else "waybill number",
        "signed_page": "страница с подписью" if ru else "signed page",
    }

    def items(fields):
        return ", ".join(names[field] for field in fields) or "—"

    labels = (
        ("запрос", "повтор", "впервые", "пропуск", "сверок заново")
        if ru
        else ("ask", "repeat", "new", "missed", "rechecks")
    )
    for case, runs in results.items():
        print(case)
        for policy, run in runs.items():
            f = run["finding"]
            print(f"  {policy} · {f['source']} · {f['record']} · {f['adjustment']} ₽")
            for label, key in zip(labels, ("asked", "repeated", "new", "missed")):
                print(f"    {label}: {items(run[key])}")
            print(f"    {labels[-1]}: {run['rechecks']}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASES)
    parser.add_argument(
        "--journal",
        action="store_true",
        help="Share the specialist's customer messages and files",
    )
    parser.add_argument("--lang", choices=("ru", "en"), default="en")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    data = json.loads(DEFAULT_DATA.read_text(encoding="utf-8"))
    results = {
        key: compare(data, messages, args.journal)
        for key, messages in CASES.items()
        if not args.case or args.case == key
    }
    if args.json:
        print(json.dumps(results, ensure_ascii=False, indent=2))
    else:
        display(results, args.lang)


if __name__ == "__main__":
    main()
