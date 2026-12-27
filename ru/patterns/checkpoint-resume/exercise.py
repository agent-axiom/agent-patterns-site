"""R22–R26. Restore CAT-417 after a lost reply. Times are simulated seconds."""

import argparse
import json
from copy import deepcopy

from experiment import DEFAULT_DATA, Catalog, lookup
from fence import acquire

WRITE_AT = 2
TTL = 10
DEADLINE = 15


class TimedCatalog(Catalog):
    """One item, serialized calls. Only the replay record expires."""

    def __init__(self, first_visible):
        super().__init__()
        self.lag = first_visible - WRITE_AT
        self.floor = 0
        self.keys = {}

    def register(self, lease):
        if lease.token <= self.floor:
            raise ValueError("expected a newer lease")
        self.floor = lease.token

    def submit(self, now, lease, intent, attempt):
        if lease.token < self.floor:
            return "stale", None
        self.floor = lease.token
        key = intent["operation"]
        saved = self.keys.get(key)
        if saved and now < saved["until"]:
            if saved["payload"] != intent["payload"]:
                return "conflict", None
            return "replay", saved["row"]
        row = self.apply(intent, attempt)
        self.pending_receipts[-1]["visible_at"] = now + self.lag
        self.rows[-1].update(writer=lease.worker, written_at=now)
        self.keys[key] = dict(payload=deepcopy(intent["payload"]), row=row, until=now + TTL)
        return "created", row

    def read(self, now, intent, attempt):
        while self.pending_receipts and self.pending_receipts[0]["visible_at"] <= now:
            self.journal.append(deepcopy(self.pending_receipts.pop(0)))
        return lookup(self.journal, intent, attempt)


def decide(now, owner, checkpoint, status):
    if checkpoint["phase"] == "review":
        return "review"
    if checkpoint["receipt"]:
        return "done"
    if now >= owner.end:
        return "claim"
    if owner.worker != "W2":
        return "standby"
    if status == "applied":
        return "confirm"
    if status != "unknown":
        return "review"
    if now < checkpoint["retry_before"]:
        return "retry"
    return "wait" if now < DEADLINE else "review"


def run(late=False, visible_at=14, unsafe=False):
    if visible_at < WRITE_AT:
        raise ValueError("K1 cannot appear before the write")
    if unsafe and (not late or visible_at <= WRITE_AT + TTL):
        raise ValueError("--unsafe requires --late and a hidden K1 at +12s")
    intent = json.loads(DEFAULT_DATA.read_text(encoding="utf-8"))["intent"]
    attempt = "A2"
    owner = acquire("W1", 0)
    catalog = TimedCatalog(visible_at)
    catalog.register(owner)
    # The worker knows the service's retry cutoff before it loses the reply.
    cp = dict(
        intent=deepcopy(intent),
        attempt=attempt,
        retry_before=WRITE_AT + TTL,
        owner=owner.worker,
        token=owner.token,
        receipt=None,
        phase="pending",
    )
    catalog.submit(WRITE_AT, owner, cp["intent"], attempt)  # Committed. Reply lost.

    steps = {}
    for case, now in zip(
        ("R22", "R23", "R24", "R25", "R26"),
        (9, 10, 12 if late else 11, 14, DEADLINE),
        strict=True,
    ):
        before = deepcopy(cp)
        status = receipt = outcome = None
        if cp["phase"] == "pending" and owner.worker == "W2" and now < owner.end:
            status, receipt = catalog.read(now, cp["intent"], attempt)
        action = decide(now, owner, cp, status)
        if unsafe and case == "R24" and action == "wait":
            action = "retry"  # Deliberately ignore the cutoff for comparison.
        if action == "claim":
            old = owner
            owner = acquire("W2", now, old)
            catalog.register(owner)
            cp.update(owner=owner.worker, token=owner.token)
            # A copy already in flight arrives after registration.
            outcome, _ = catalog.submit(now, old, cp["intent"], attempt)
        elif action == "retry":
            outcome, receipt = catalog.submit(now, owner, cp["intent"], attempt)
            if outcome == "conflict":
                action = "review"
            elif receipt is None:
                raise RuntimeError(outcome)
        if action in ("confirm", "retry"):
            cp.update(phase="done", receipt=receipt)
        elif action == "review":
            cp.update(phase="review")
        steps[case] = dict(
            at_s=now,
            before=before,
            lookup=status,
            action=action,
            write_status=outcome,
            after=deepcopy(cp),
        )

    return dict(
        steps=steps,
        checkpoint=cp,
        history=catalog.rows,
        duplicates=max(0, len(catalog.rows) - 1),
    )


HINTS = {
    "R22": ("До какой секунды действует аренда W1?", "When does W1's lease end?"),
    "R23": ("Кто вправе сменить токен?", "Who can take over the lease?"),
    "R24": (
        "Сверьте время обработки и срок ключа.",
        "Compare processing time with the key cutoff.",
    ),
    "R25": (
        "Проверьте квитанцию и видимость K1.",
        "Check the saved receipt and K1 visibility.",
    ),
    "R26": ("Что известно к концу ожидания?", "What is known at the deadline?"),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--late", action="store_true", help="Move R24 from +11s to +12s"
    )
    parser.add_argument(
        "--show-at", type=int, default=14, help="First second showing K1"
    )
    parser.add_argument("--lang", choices=("en", "ru"), default="en")
    parser.add_argument(
        "--unsafe", action="store_true", help="Retry at expiry in the simulation"
    )
    view = parser.add_mutually_exclusive_group()
    view.add_argument(
        "--check", action="store_true", help="Check five answers without the solution"
    )
    view.add_argument("--json", action="store_true")
    args = parser.parse_args()
    if args.unsafe and args.check:
        parser.error("Use --check without --unsafe")
    try:
        result = run(args.late, args.show_at, args.unsafe)
    except ValueError as err:
        parser.error(str(err))
    ru = args.lang == "ru"
    steps = result["steps"]
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    elif args.check:
        try:
            tokens = (
                input(
                    "R22–R26 (через пробел)\n" if ru else "R22–R26 (space-separated)\n"
                )
                .lower()
                .split()
            )
        except EOFError:
            tokens = []
        if len(tokens) != len(steps):
            parser.error("Введите пять ответов" if ru else "Enter five answers")
        for (case, step), token in zip(steps.items(), tokens, strict=True):
            print(
                case, "OK" if token == step["action"] else HINTS[case][0 if ru else 1]
            )
    else:
        for case, step in steps.items():
            cp = step["after"]
            print(
                f"{case} +{step['at_s']}s · {cp['owner']}/{cp['token']} · "
                f"{step['lookup'] or '—'} → {step['action']} · "
                f"{step['write_status'] or '—'} · {cp['receipt'] or '—'}"
            )
        print(
            "История" if ru else "History",
            ", ".join(f"{r['row']} ({r['writer']})" for r in result["history"]),
            "·",
            "дублей" if ru else "duplicates",
            result["duplicates"],
        )


if __name__ == "__main__":
    main()
