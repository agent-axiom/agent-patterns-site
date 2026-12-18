"""H23–H28. One disputed invoice, two service records and an inaccessible attachment."""

import argparse
import json
import sqlite3
from contextlib import closing

import attachment
import timeout
from experiment import Ticket

DATA = {
    "ticket": "ОБ-94",
    "invoice": "Б-318",
    "initial": {"id": "M1", "line": "delivery"},
    "correction": {"id": "M2", "line": "carry"},
    "lines": {
        "delivery": {
            "record": "A31",
            "units_billed": 4,
            "units_confirmed": 3,
            "unit_price": 450,
        },
        "carry": {
            "record": "A32",
            "units_billed": 2,
            "units_confirmed": 1,
            "unit_price": 450,
        },
    },
}
# The access decision applies to specialist A on this ticket and file only.
FILES = {
    "cropped": ("denied", "granted", "cropped"),
    "complete": ("denied", "granted", "complete"),
    "restricted": ("denied", "restricted"),
}


def route_for(data, required_owner):
    for mode in ("consult", "handoff"):
        trial = Ticket(data, mode)
        trial.request()
        trial.accept()
        if trial.owner == required_owner:
            return mode
    raise ValueError(required_owner)


def run(photo="cropped", data=DATA):
    advice = route_for(data, "support")
    transfer = route_for(data, "specialist")
    ticket = Ticket(data, transfer)
    ref = data["ticket"]
    ticket.advance("request")
    with closing(sqlite3.connect(":memory:")) as db:
        timeout.setup(db, ref, single_reply=True)
        if not timeout.accept(db, ref, "T1", "A"):
            raise RuntimeError("Could not accept T1")
        ticket.advance("accept")
        ticket.advance("inspect")
        original = ticket.finding
        # The acknowledgement is lost. Support sees the accepted offer on read.
        owners = timeout.owners(db, ref)
        if owners != ["A"]:
            raise RuntimeError("Unresolved handoff")
        actor = {"specialist": owners[0], "support": "support"}
        ticket.advance("amend")
        if original["rev"] != ticket.journal[-1]["rev"]:
            ticket.advance("inspect")

        events = FILES[photo]
        first = attachment.decide(events[0], "inspect")
        review = attachment.replay(events, "inspect")
        if review["ready"]:
            ticket.advance("send")

    answers = {
        "H23": advice,
        "H24": transfer,
        "H25": "read",
        "H26": actor[ticket.correction_recipient] + "/" + ticket.finding["record"],
        "H27": {"check_access": "access", "ask_again": "copy"}[first],
        "H28": {"ask_full_page": "retake", "ready": "reply", "policy_review": "hold"}[
            review["decision"]
        ],
    }
    return {
        "answers": answers,
        "ticket": ref,
        "invoice": data["invoice"],
        "timeout": {"offer": "T1", "owners": owners},
        "original": original,
        "file": "F81",
        "review": review,
        **ticket.report(),
    }


HINTS = {
    "H23": ("Кто ведёт диалог с клиентом?", "Who manages the customer conversation?"),
    "H24": ("Кто вправе решить спор?", "Who may settle the dispute?"),
    "H25": ("Что доказывает истечение минуты?", "What does the elapsed minute prove?"),
    "H26": (
        "Сверьте получателя и акт по M2.",
        "Check the recipient and record for M2.",
    ),
    "H27": (
        "Что известно о содержимом файла?",
        "What do you know about the file contents?",
    ),
    "H28": ("Что показало повторное открытие?", "What did the second read show?"),
}


def check(answers, line, ru):
    guesses = line.split()
    if len(guesses) != len(answers):
        raise ValueError("Введите шесть ответов" if ru else "Enter six answers")
    return {
        case: "OK" if guess.lower() == value.lower() else HINTS[case][0 if ru else 1]
        for (case, value), guess in zip(answers.items(), guesses)
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lang", choices=("en", "ru"), default="en")
    parser.add_argument("--photo", choices=FILES, default="cropped")
    view = parser.add_mutually_exclusive_group()
    view.add_argument("--check", action="store_true")
    view.add_argument("--json", action="store_true")
    args = parser.parse_args()
    ru = args.lang == "ru"
    if args.check and args.photo != "cropped":
        parser.error("--check requires --photo cropped")
    result = run(args.photo)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    elif args.check:
        try:
            line = input(
                "H23–H28 (через пробел)\n" if ru else "H23–H28 (space-separated)\n"
            )
            feedback = check(result["answers"], line, ru)
        except (EOFError, ValueError) as error:
            parser.error(str(error) or "H23–H28?")
        for case, hint in feedback.items():
            print(case, hint)
    else:
        for case, answer in result["answers"].items():
            print(case, answer)
        for item in (result["original"], result["finding"]):
            print(item["source"], item["record"], item["adjustment"], "₽")
        print(
            result["file"], " → ".join(value for _, value in result["review"]["trace"])
        )
        print("Итоговых ответов" if ru else "Final replies", len(result["outbox"]))


if __name__ == "__main__":
    main()
