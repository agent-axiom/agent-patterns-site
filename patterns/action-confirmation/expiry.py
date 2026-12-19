"""B16–B21. A ten-minute rescheduling offer. No network or real-time waits."""

import argparse
import json
from datetime import datetime, timedelta

from experiment import DEFAULT_DATA
from price import PricedSession

# Service clock in seconds since 10:00:00. Each case starts from scratch.
LIFETIME = 600
POLICIES = ("reuse", "reconfirm")
# First write attempt, then the continuation of the scenario.
CASES = {
    "B16": (599, None),
    "B17": (600, None),
    "B18": (900, None),
    "B19": (900, "confirm"),
    "B20": (900, "decline"),
    "B21": (599, "retry"),
}


class TimedSession(PricedSession):
    def __init__(self, booking, deadline_policy):
        # Both policies still verify the fee on every write.
        super().__init__(booking, policy="reconfirm")
        if deadline_policy not in POLICIES:
            raise ValueError(deadline_policy)
        self.deadline_policy = deadline_policy
        self.now = 0

    def at(self, second, key, event):
        if second < self.now:
            raise ValueError("Service clock cannot go backwards")
        self.now = second
        self.advance(key, event)
        step = self.trace[-1]
        step["at"] = self.now
        if "proposal" in event:
            step["reply_to"] = event["proposal"]
        return step["status"]

    def offer(self, event):
        status = super().offer(event)
        if status == "offered":
            self.proposal.update(issued_at=self.now, expires_at=self.now + LIFETIME)
        return status

    def expire(self):
        self.phase = "expired"
        self.approval = None
        return "expired"

    def decide(self, event):
        status = super().decide(event)
        if status == "confirmed":
            if self.now >= self.proposal["expires_at"]:
                return self.expire()
            self.approval["confirmed_at"] = self.now
        return status

    def apply(self):
        if self.phase == "open" and self.approval is not None:
            deadline = self.approval["binding"]["expires_at"]
            if self.deadline_policy == "reconfirm":
                if self.now >= deadline:
                    return self.expire()

        status = super().apply()
        if status == "applied":
            self.writes[-1].update(
                confirmed_at=self.approval["confirmed_at"],
                expires_at=self.approval["binding"]["expires_at"],
                applied_at=self.now,
            )
        return status


def run(data, case, policy, first=False):
    second, follow_up = CASES[case]
    session = TimedSession(data["booking"], policy)
    target = data["events"]["offer15"]["date"]

    def show(at, card):
        session.at(at, card, dict(kind="offer", id=card, date=target))

    def reply(at, message, card, kind="confirm"):
        session.at(
            at,
            message,
            dict(
                kind=kind,
                id=message,
                actor=data["booking"]["owner"],
                date=target,
                proposal=card,
            ),
        )

    show(0, "Q4")
    reply(480, "M7", "Q4")
    status = session.at(second, "apply", {"kind": "apply"})
    if not first:
        if status == "expired":
            show(second, "Q5")
            if follow_up == "confirm":
                reply(second + 30, "M7", "Q4")  # Late copy of the original click.
                reply(second + 60, "M8", "Q5")
                session.at(second + 61, "apply", {"kind": "apply"})
            elif follow_up == "decline":
                reply(second + 60, "M9", "Q5", "decline")
        elif follow_up == "retry":
            session.at(900, "retry", {"kind": "apply"})
    return session.report()


def clock(second):
    return (datetime(2026, 10, 1, 10) + timedelta(seconds=second)).strftime("%H:%M:%S")


def display(results, ru):
    until = "до" if ru else "until"
    count = "записей" if ru else "writes"
    for case, policies in results.items():
        print(case)
        for policy, result in policies.items():
            print(f"  {policy}")
            for step in result["trace"]:
                text = step["status"]
                if "reply_to" in step:
                    text = f"{step['reply_to']} · {text}"
                if "shown" in step:
                    card = step["shown"]
                    text = (
                        f"{card['booking']} · {card['from_date']} → {card['to_date']} · "
                        f"{card['fee_rub']} ₽ · {until} {clock(card['expires_at'])}"
                    )
                print(f"    {clock(step['at'])} {step['event']} · {text}")
            booking = result["booking"]
            print(
                f"    {booking['date']} · v{booking['version']} · {count} {len(result['writes'])}"
            )
            for w in result["writes"]:
                print(
                    f"    {w['proposal']} · {w['source']} · {clock(w['applied_at'])} · "
                    f"{until} {clock(w['expires_at'])}"
                )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASES)
    parser.add_argument(
        "--first", action="store_true", help="Stop just after the first write attempt"
    )
    parser.add_argument("--lang", choices=("en", "ru"), default="en")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    data = json.loads(DEFAULT_DATA.read_text(encoding="utf-8"))
    results = {
        case: {policy: run(data, case, policy, args.first) for policy in POLICIES}
        for case in CASES
        if not args.case or args.case == case
    }
    if args.json:
        print(json.dumps(results, ensure_ascii=False, indent=2))
    else:
        display(results, args.lang == "ru")


if __name__ == "__main__":
    main()
