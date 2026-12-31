"""B8. Simulate a restart after approval and before the first write."""

import argparse
import json

from experiment import DEFAULT_DATA, Session

DATA = json.loads(DEFAULT_DATA.read_text(encoding="utf-8"))
EVENTS = DATA["events"]


def confirm(session):
    for key in ("offer15", "yes15"):
        session.advance(key, EVENTS[key])


def resume(booking, snapshot):
    """Restore only the state needed for the pending write, keeping the live booking."""
    session = Session(booking, "bound")
    if snapshot is not None:
        session.proposal = snapshot["proposal"]
        session.approval = snapshot["approval"]
        session.phase = snapshot["phase"]
    return session


def compare(*, unchanged=False):
    live = Session(DATA["booking"], "bound")
    confirm(live)
    snapshot = live.report()  # Independent copy at the time of M2.
    if not unchanged:
        live.advance("edit", EVENTS["edit"])
    current = live.booking.copy()

    # Counterexample. The customer never saw this rebuilt P1.
    rebuilt = Session(current, "bound")
    confirm(rebuilt)

    runs = {
        "live": live,
        "rebuilt": rebuilt,
        "restored": resume(current, snapshot),
        "lost": resume(current, None),
    }
    results = {}
    for name, session in runs.items():
        session.advance("apply", EVENTS["apply"])
        results[name] = session.report()
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lang", choices=("ru", "en"), default="en")
    parser.add_argument("--unchanged", action="store_true", help="Skip the administrator's edit")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    runs = compare(unchanged=args.unchanged)
    if args.json:
        print(json.dumps(runs, indent=2))
        return

    ru = args.lang == "ru"
    print("Вариант | P1 до переноса | Результат | Бронь | Записей" if ru else
          "Run | P1 before move | Result | Booking | Writes")
    for name, label in (("live", "Без сбоя"), ("rebuilt", "Собрали P1 заново"),
                        ("restored", "Вернули снимок"), ("lost", "Снимок потерян")):
        run = runs[name]
        card = run["proposal"]
        booking = run["booking"]
        start = f'{card["from_date"]} v{card["base_version"]}' if card else "—"
        end = f'{booking["date"]} v{booking["version"]}'
        print(label if ru else name, start, run["trace"][-1]["status"], end,
              len(run["writes"]), sep=" | ")
    if not args.unchanged:
        print("При повторе M2 помощник отнёс старый ответ к карточке, которой клиент не видел."
              if ru else "Replaying M2 attached the old reply to a card the customer never saw.")
    print("Без снимка покажите новую карточку и запросите подтверждение."
          if ru else "With no snapshot, show a new card and ask for approval.")


if __name__ == "__main__":
    main()
