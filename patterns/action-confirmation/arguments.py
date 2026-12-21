"""Replay a confirmed P1 with an independently assembled reschedule call."""

import argparse
from dataclasses import asdict, dataclass, replace
from itertools import product
import json

from experiment import DEFAULT_DATA, Session

DATA = json.loads(DEFAULT_DATA.read_text(encoding="utf-8"))
BOOKINGS = (DATA["booking"]["id"], "BR-205")
DAYS = ("15", "16")


@dataclass(frozen=True)
class Call:
    action: str
    booking: str
    from_date: str
    to_date: str
    base_version: int

    @classmethod
    def from_card(cls, card):
        return cls(card["action"], card["booking"], card["from_date"],
                   card["to_date"], card["base_version"])


class Calendar:
    """Local, sequential tool. Both bookings belong to the same customer."""

    def __init__(self):
        self.rows = {key: {**DATA["booking"], "id": key} for key in BOOKINGS}
        self.calls = []
        self.writes = []

    def reschedule(self, actor, call):
        self.calls.append(asdict(call))
        row = self.rows[call.booking]
        if call.action != "reschedule" or row["owner"] != actor:
            return "not_allowed"
        if row["version"] != call.base_version or row["date"] != call.from_date:
            return "stale_booking"
        row.update(date=call.to_date, version=row["version"] + 1)
        self.writes.append(row.copy())
        return "applied"


def execute(session, actual, calendar, *, check_args):
    approval = session.approval
    if session.phase != "open" or approval is None:
        return "no_approval"
    card = approval["binding"]
    if (card != session.proposal or approval["kind"] != "confirm"
            or approval["actor"] != card["owner"]):
        return "wrong_approval"
    if check_args and actual != Call.from_card(card):
        return "argument_mismatch"
    return calendar.reschedule(approval["actor"], actual)


def compare(booking, day, revoke=False):
    session = Session(DATA["booking"], "bound")
    session.offer(DATA["events"]["offer15"])
    if session.decide(DATA["events"]["yes15"]) != "confirmed":
        raise ValueError("P1 must be confirmed first")
    approved = Call.from_card(session.approval["binding"])
    # Simulate an adapter reading a different booking or date after M2.
    actual = replace(approved, booking=booking, to_date=f"2026-10-{day}")
    if revoke:
        session.decide(DATA["events"]["no"])
    report = {"approved": asdict(approved), "actual": asdict(actual), "revoked": revoke}
    for policy in ("approval_only", "match_args"):
        calendar = Calendar()
        status = execute(session, actual, calendar, check_args=policy == "match_args")
        report[policy] = {"status": status, "calls": calendar.calls,
                          "writes": calendar.writes, "rows": calendar.rows}
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--booking", choices=BOOKINGS, default=BOOKINGS[0])
    parser.add_argument("--day", choices=DAYS, default="16")
    parser.add_argument("--revoke", action="store_true", help="Withdraw consent after M2")
    parser.add_argument("--lang", choices=("ru", "en"), default="en")
    view = parser.add_mutually_exclusive_group()
    view.add_argument("--json", action="store_true")
    view.add_argument("--bundle", action="store_true")
    args = parser.parse_args()
    if args.bundle:
        print(json.dumps([compare(*c) for c in product(BOOKINGS, DAYS, (False, True))]))
        return
    report = compare(args.booking, args.day, args.revoke)
    if args.json:
        print(json.dumps(report, indent=2))
        return
    ru = args.lang == "ru"
    for key, label in (("approved", "Подтверждено"), ("actual", "К вызову")):
        call = report[key]
        print(label if ru else key, call["booking"], call["to_date"])
    if report["revoked"]:
        print("Согласие отозвано" if ru else "Consent withdrawn")
    for policy in ("approval_only", "match_args"):
        row = report[policy]
        print(policy, row["status"])
        print("  Вызовы:" if ru else "  Calls:", len(row["calls"]),
              "записи:" if ru else "writes:", len(row["writes"]))
        for key, value in row["rows"].items():
            print(f'  {key} · {value["date"]} · v{value["version"]}')


if __name__ == "__main__":
    main()
