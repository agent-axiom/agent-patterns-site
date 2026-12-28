"""B22–B29. Does a participant have authority to reschedule this booking?"""

import argparse
import json
from dataclasses import asdict, dataclass, replace

from experiment import DEFAULT_DATA
from expiry import TimedSession, clock


@dataclass(frozen=True)
class Grant:
    id: str
    owner: str
    delegate: str
    booking: str
    action: str
    limit_rub: int

    def covers(self, actor, card):
        return (
            self.owner == card["owner"]
            and self.delegate == actor
            and self.booking == card["booking"]
            and self.action == card["action"]
            and card["fee_rub"] <= self.limit_rub
        )


# Trusted service fixtures. Each case starts with a fresh booking and registry.
G1 = Grant("G1", "C-17", "C-42", "BR-204", "reschedule", 500)
CASES = {
    "B22": None,
    "B23": G1,
    "B24": replace(G1, id="G3", booking="BR-205"),
    "B25": replace(G1, id="G4", action="view"),
    "B26": replace(G1, id="G5", limit_rub=300),
    "B27": G1,
    "B28": G1,
    "B29": G1,
}
POLICIES = ("chat", "checked")


class DelegatedSession(TimedSession):
    def __init__(self, booking, policy, grant):
        super().__init__(booking, deadline_policy="reconfirm")
        if policy not in POLICIES:
            raise ValueError(policy)
        self.access_policy = policy
        self.participants = {booking["owner"], "C-42"}
        self.grant = grant
        self.decisions = set()

    def basis(self, actor, card):
        if actor == self.booking["owner"]:
            return "owner"
        if actor not in self.participants:
            return None
        if self.access_policy == "chat":
            return "chat"
        if self.grant and self.grant.covers(actor, card):
            return self.grant.id
        return None

    def can_decide(self, event):
        if super().can_decide(event):
            return True
        return (
            event["kind"] == "confirm"
            and self.proposal is not None
            and self.basis(event["actor"], self.proposal) is not None
        )

    def decide(self, event):
        key = (event["actor"], event["id"])
        if key in self.decisions:
            return "duplicate"
        self.decisions.add(key)
        status = super().decide(event)
        if status == "unknown_actor":
            return "not_authorized"
        if status == "confirmed":
            self.approval["basis"] = self.basis(event["actor"], self.proposal)
        return status

    def apply(self):
        if self.phase == "open" and self.approval is not None:
            actor = self.approval["actor"]
            current = self.basis(actor, self.proposal)
            original = self.approval["basis"]
            if current is None or current != original:
                self.approval = None
                return "authority_changed"

        status = super().apply()
        if status == "applied":
            self.writes[-1].update(
                owner=self.booking["owner"],
                actor=self.approval["actor"],
                basis=self.approval["basis"],
            )
        return status


def run(data, case, policy, first=False, *, delayed_first=False):
    if delayed_first and case != "B28":
        raise ValueError("delayed_first requires B28")
    session = DelegatedSession(data["booking"], policy, CASES[case])
    target = data["events"]["offer15"]["date"]
    session.at(0, "Q6", dict(kind="offer", id="Q6", date=target))
    # Actor comes from the authenticated session, not the message text.
    click = dict(kind="confirm", actor="C-42", id="M10", proposal="Q6", date=target)
    # With delayed delivery the service has no record of the 10:02 click.
    if not delayed_first:
        session.at(120, "M10", click)
        initial = session.report()["approval"]
    history = [{"at": 0, "grant": asdict(session.grant) if session.grant else None}]
    if not first or delayed_first:
        if case in ("B27", "B28", "B29"):
            session.grant = None
            history.append({"at": 180, "grant": None})
        if case in ("B28", "B29"):
            session.grant = replace(G1, id="G2")
            history.append({"at": 210, "grant": asdict(session.grant)})
            session.at(220, "M10", click)
            if delayed_first:
                initial = session.report()["approval"]
    if not first:
        if case == "B29":
            session.at(230, "M11", dict(click, id="M11"))
        session.at(240, "apply", {"kind": "apply"})
    return {
        **session.report(),
        "click": click,
        "at_click": initial,
        "registry": history,
    }


def display(results, ru):
    for case, policies in results.items():
        history = policies["checked"]["registry"]
        changes = [
            clock(item["at"]) + " " + (item["grant"]["id"] if item["grant"] else "—")
            for item in history
        ]
        print(case, " → ".join(changes))
        for policy, result in policies.items():
            approval = result["at_click"]
            basis = approval["basis"] if approval else "—"
            booking = result["booking"]
            trail = " → ".join(step["status"] for step in result["trace"][1:])
            print(f"  {policy:<7} {result['click']['actor']} · {basis} · {trail}")
            label = "записей" if ru else "writes"
            print(
                f"    {booking['date']} · v{booking['version']} · {label} {len(result['writes'])}"
            )

            for write in result["writes"]:
                print(
                    f"    {write['proposal']} · {write['source']} · {write['actor']} · {write['basis']}"
                )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASES)
    parser.add_argument(
        "--first", action="store_true", help="Stop after the first registration of M10"
    )
    parser.add_argument(
        "--delayed-first", action="store_true",
        help="B28 only: first process M10 at 10:03:40, after G2 is issued",
    )
    parser.add_argument("--lang", choices=("ru", "en"), default="en")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    if args.delayed_first and args.case != "B28":
        parser.error("--delayed-first requires --case B28")
    data = json.loads(DEFAULT_DATA.read_text(encoding="utf-8"))
    results = {
        case: {
            p: run(data, case, p, args.first, delayed_first=args.delayed_first)
            for p in POLICIES
        }
        for case in CASES
        if not args.case or case == args.case
    }
    if args.json:
        print(json.dumps(results, ensure_ascii=False, indent=2))
    else:
        if args.delayed_first:
            print(
                "M10: нажатие в 10:02, первая обработка в 10:03:40"
                if args.lang == "ru"
                else "M10: clicked at 10:02, first processed at 10:03:40"
            )
        display(results, args.lang == "ru")


if __name__ == "__main__":
    main()
