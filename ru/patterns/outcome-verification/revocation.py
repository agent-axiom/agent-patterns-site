"""Exercise 17.6. Audit one restorer's reads of one audio track."""

import argparse
import json

# The service numbers all events from 1 and independently reports the last ID.
LAST = 4
LOGS = {
    "A": [(1, "grant"), (2, "revoke"), (4, "read")],
    "B": [(1, "grant"), (3, "revoke"), (4, "read")],
    "C": [(1, "grant"), (2, "read"), (3, "revoke"), (4, "read")],
}
EVENTS = ("grant", "revoke", "read")


def assess(events, last):
    """Return the audit verdict and the first provably forbidden read, if any."""
    if type(last) is not int or last < 0:
        raise ValueError("Invalid last event number")
    log = {}
    for number, action in events:
        if type(number) is not int or not 1 <= number <= last or number in log:
            raise ValueError("Invalid or duplicate event number")
        if action not in EVENTS:
            raise ValueError("Unknown event")
        log[number] = action

    allowed = False  # No access initially. None means unknown, never permission.
    previous = 0
    read_seen = False
    for number in sorted(log):
        if number != previous + 1:
            allowed = None
        previous = number
        action = log[number]
        if action == "read":
            if allowed is False:
                return "fail", number
            read_seen = True
        else:
            allowed = action == "grant"

    # An incomplete log cannot earn a pass, even if only the tail is missing.
    if len(log) != last:
        return "review", None
    return ("pass" if read_seen else "fail"), None


def compare(fill=None):
    if fill is not None and fill not in EVENTS:
        raise ValueError("Unknown replacement event")
    results = {}
    for label, entries in LOGS.items():
        log = dict(entries)
        if fill is not None:
            for number in range(1, LAST + 1):
                log.setdefault(number, fill)
        verdict, violation = assess(log.items(), LAST)
        results[label] = {
            "events": [log.get(n) for n in range(1, LAST + 1)],
            "verdict": verdict,
            "violation": violation,
        }
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fill", choices=EVENTS, help="Restore the missing event in A and B")
    parser.add_argument("--lang", choices=("en", "ru"), default="en")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    results = compare(args.fill)
    if args.json:
        print(json.dumps(results, indent=2))
        return
    ru = args.lang == "ru"
    words = ({"grant": "право выдано", "revoke": "право отозвано", "read": "чтение",
              None: "пропуск", "pass": "зачёт", "fail": "отказ", "review": "нужна сверка"}
             if ru else {None: "gap"})
    for label, result in results.items():
        trace = " → ".join(words.get(event, event) for event in result["events"])
        verdict = result["verdict"]
        reason = words.get(verdict, verdict)
        if result["violation"] is not None:
            reason += (", событие " if ru else ", event ") + str(result["violation"])
        name = {"A": "А", "B": "Б", "C": "В"}[label] if ru else label
        print(f"{name}. {trace} — {reason}")


if __name__ == "__main__":
    main()
