"""B30–B35. Six write attempts for a single booking. Python 3.12+, offline."""

import argparse
import json
from copy import deepcopy
from dataclasses import asdict, replace

from authority import DelegatedSession, G1
from experiment import DEFAULT_DATA
from expiry import clock

# The executor decides. These labels translate its results into reader answers.
ANSWERS = {
    "applied": "move",
    "authority_changed": "rights",
    "duplicate": "done",
    "expired": "time",
    "no_approval": "wait",
    "price_changed": "price",
}


def run(late=False):
    data = json.loads(DEFAULT_DATA.read_text(encoding="utf-8"))
    target = data["events"]["offer15"]["date"]
    owner = data["booking"]["owner"]
    grant = replace(G1, id="G6", limit_rub=800)
    session = DelegatedSession(data["booking"], "checked", grant)
    attempts = {}

    def offer(at, card):
        session.at(at, card, dict(kind="offer", id=card, date=target))

    def confirm(at, card, message, actor):
        event = dict(
            kind="confirm", id=message, actor=actor, proposal=card, date=target
        )
        session.at(at, message, event)

    def attempt(at, case):
        # Preserve evidence that apply() may invalidate or replace.
        snapshot = {
            "phase": session.phase,
            "card": session.proposal.copy(),
            "approval": deepcopy(session.approval),
            "fee_rub": session.fee_rub,
            "grant": asdict(session.grant) if session.grant else None,
        }
        count = len(session.writes)
        status = session.at(at, case, {"kind": "apply"})
        attempts[case] = {
            "at": at,
            "before": snapshot,
            "status": status,
            "answer": ANSWERS[status],
            "new_writes": len(session.writes) - count,
            "booking": session.booking.copy(),
        }

    # Seconds from 10:00:00 on the booking service clock.
    offer(0, "Q7")
    confirm(120, "Q7", "M12", grant.delegate)
    session.fee_rub = 700
    attempt(240, "B30")

    offer(300, "Q8")
    confirm(720, "Q8", "M13", grant.delegate)
    attempt(900, "B31")

    offer(960, "Q9")
    confirm(1020, "Q9", "M14", grant.delegate)
    session.grant = None
    attempt(1140, "B32")

    session.grant = replace(grant, id="G7")
    confirm(1230, "Q9", "M14", grant.delegate)  # Redelivery of the same event.
    attempt(1260, "B33")

    confirm(1320, "Q9", "M15", owner)
    attempt(1560 if late else 1559, "B34")
    attempt(1620, "B35")
    return {"attempts": attempts, "trace": session.trace, "writes": session.writes}


HINTS = {
    "B30": (
        "Сравните лимит и сумму на кнопке.",
        "Compare the limit with the button amount.",
    ),
    "B31": ("От какого момента идёт отсчёт?", "When does the clock start?"),
    "B32": ("Сверьте права в два момента.", "Check authority at both instants."),
    "B33": ("Сравните номера нажатий.", "Compare the click IDs."),
    "B34": (
        "Кто нажал кнопку и когда пишем?",
        "Who clicked and when does the write run?",
    ),
    "B35": ("Что записано до повтора?", "What was recorded before the retry?"),
}


def check(attempts, line, ru):
    tokens = line.lower().split()
    if len(tokens) != len(attempts):
        raise ValueError("Введите шесть ответов" if ru else "Enter six answers")
    return {
        case: "OK" if token == result["answer"] else HINTS[case][0 if ru else 1]
        for (case, result), token in zip(attempts.items(), tokens)
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lang", choices=("ru", "en"), default="en")
    parser.add_argument("--late", action="store_true", help="Delay B34 by one second")
    view = parser.add_mutually_exclusive_group()
    view.add_argument(
        "--check",
        action="store_true",
        help="Check six guesses without showing solutions",
    )
    view.add_argument("--json", action="store_true")
    args = parser.parse_args()
    ru = args.lang == "ru"
    result = run(args.late)
    attempts = result["attempts"]
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    elif args.check:
        try:
            line = input(
                "B30–B35 (через пробел)\n" if ru else "B30–B35 (space-separated)\n"
            )
            feedback = check(attempts, line, ru)
        except (ValueError, EOFError) as error:
            parser.error(str(error) or "B30–B35?")
        for case, hint in feedback.items():
            print(case, hint)
    else:
        for case, item in attempts.items():
            booking = item["booking"]
            print(
                f"{case} {clock(item['at'])} · {item['answer']} ({item['status']}) · "
                f"{booking['date']} v{booking['version']} · +{item['new_writes']}"
            )
        print("Всего переносов" if ru else "Total moves", len(result["writes"]))
        for write in result["writes"]:
            print(
                f"{write['proposal']} · {write['source']} · {write['actor']} · "
                f"{write['basis']} · {write['fee_rub']} ₽"
            )


if __name__ == "__main__":
    main()
