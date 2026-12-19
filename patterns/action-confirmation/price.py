"""B10–B15. A rescheduling fee can change independently of the booking."""

import argparse
import json

from experiment import DEFAULT_DATA, Session

# Current fee at each attempted write, then the owner's response if requoted.
CASES = {
    "B10": [(500, None)],
    "B11": [(900, None)],
    "B12": [(900, "confirm"), (900, None)],
    "B13": [(900, "decline")],
    "B14": [(300, None)],
    "B15": [(900, "confirm"), (1100, None)],
}
POLICIES = ("reuse", "reconfirm")


class PricedSession(Session):
    """Both policies keep the date, identity and version checks from B1–B9."""

    def __init__(self, booking, policy):
        super().__init__(booking, mode="bound")
        if policy not in POLICIES:
            raise ValueError(policy)
        self.policy = policy
        self.fee_rub = 500

    def offer(self, event):
        status = super().offer(event)
        if status == "offered":
            self.proposal["fee_rub"] = self.fee_rub
        return status

    def apply(self):
        # One simulated service operation. No events can interleave here.
        if self.phase == "open" and self.approval is not None:
            approved = self.approval["binding"]["fee_rub"]
            changed = self.fee_rub != approved
            if changed and self.policy == "reconfirm":
                self.approval = None
                self.phase = "expired"
                return "price_changed"

        status = super().apply()
        if status == "applied":
            self.writes[-1].update(
                approved_rub=self.approval["binding"]["fee_rub"],
                fee_rub=self.fee_rub,
            )
            self.booking["fee_rub"] = self.fee_rub
        return status


def run(data, policy, rounds, first=False):
    booking = data["booking"]
    target = data["events"]["offer15"]["date"]
    session = PricedSession(booking, policy)

    def show(number):
        key = f"Q{number}"
        session.advance(key, {"kind": "offer", "id": key, "date": target})

    def answer(number, kind):
        key = f"M{number + 4}"
        # A click references a specific displayed card, including its fee.
        session.advance(
            key,
            {
                "kind": kind,
                "id": key,
                "actor": booking["owner"],
                "proposal": f"Q{number}",
                "date": target,
            },
        )

    show(1)
    answer(1, "confirm")
    for number, (fee, reply) in enumerate(rounds, start=2):
        session.fee_rub = fee
        session.advance("apply", {"kind": "apply"})
        attempt = session.trace[-1]
        attempt["fee_rub"] = fee
        if attempt["status"] != "price_changed":
            break
        show(number)
        if first or reply is None:
            break
        answer(number, reply)
        if reply == "decline":
            break
    return session.report()


def display(results, ru):
    for case, policies in results.items():
        print(case)
        for policy, result in policies.items():
            print(f"  {policy}")
            for step in result["trace"]:
                if "shown" in step:
                    card = step["shown"]
                    print(
                        f"    {card['id']} · {card['booking']} · "
                        f"{card['from_date']} → {card['to_date']} · {card['fee_rub']} ₽"
                    )
                elif step["event"] == "apply":
                    print(f"    {step['fee_rub']} ₽ → {step['status']}")
                else:
                    print(
                        f"    {step['event']} → {step['proposal']} · {step['status']}"
                    )
            booking = result["booking"]
            label = "записей" if ru else "writes"
            print(
                f"    {booking['date']} · v{booking['version']} · {label} {len(result['writes'])}"
            )
            for w in result["writes"]:
                label = "согласовано / записано" if ru else "approved / recorded"
                print(
                    f"    {w['proposal']} · {w['source']} · {label} "
                    f"{w['approved_rub']} / {w['fee_rub']} ₽"
                )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASES)
    parser.add_argument(
        "--first", action="store_true", help="Stop before any response to a new price"
    )
    parser.add_argument("--lang", choices=("en", "ru"), default="en")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    data = json.loads(DEFAULT_DATA.read_text(encoding="utf-8"))
    results = {
        key: {policy: run(data, policy, rounds, args.first) for policy in POLICIES}
        for key, rounds in CASES.items()
        if not args.case or args.case == key
    }
    if args.json:
        print(json.dumps(results, indent=2, ensure_ascii=False))
    else:
        display(results, args.lang == "ru")


if __name__ == "__main__":
    main()
