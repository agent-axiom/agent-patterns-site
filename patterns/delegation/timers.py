"""Chapters 1 and 7. A virtual timetable in minutes, with no real calls or sleeps."""

import argparse
import json

HALL_READY = 2  # The hall check always starts at task time zero.
ISSUE_TIME = 1
PLANS = ("S", "P", "R")  # Also the tie-break order.


def schedule(plan, status, delay, *, timeout, deadline, budget, reserve):
    """Forecast a plan, including the cost of actions it would need to finish."""
    if plan not in PLANS or status not in ("ok", "down", "late"):
        raise ValueError("Unknown plan or response")
    if min(delay, timeout, deadline, budget) < 0:
        raise ValueError("Times and budget must be nonnegative")

    cost = 2  # Hall check.
    sent = arrived = expires = backup_at = None
    if plan == "R":  # Start the backup immediately instead of consulting the catalogue.
        backup_at = 0
    else:
        sent = HALL_READY if plan == "S" else 0
        cost += 1  # A request costs one unit, even if it times out.
        expires = sent + timeout
        arrived = sent + delay
        if status != "ok" or arrived > expires:
            # A refusal or stale record can arrive before the timeout.
            backup_at = min(arrived, expires)

    if backup_at is None:
        copy_ready = arrived
    elif reserve:
        cost += 4
        copy_ready = backup_at + 2
    else:
        copy_ready = None

    finish = None
    if copy_ready is not None:
        finish = max(HALL_READY, copy_ready) + ISSUE_TIME
        cost += 1
    eligible = finish is not None and finish <= deadline and cost <= budget
    return dict(sent=sent, arrived=arrived, expires=expires, backup_at=backup_at,
                finish=finish, cost=cost, eligible=eligible)


def compare(outcomes, *, timeout=2, deadline=4, budget=4, reserve=True):
    """Choose one plan in advance. It must work in every supplied scenario."""
    outcomes = list(outcomes)
    if not outcomes:
        raise ValueError("Supply at least one scenario")
    schedules = {}
    feasible = []
    for plan in PLANS:
        rows = [schedule(plan, status, delay, timeout=timeout, deadline=deadline,
                         budget=budget, reserve=reserve) for status, delay in outcomes]
        schedules[plan] = rows
        if all(row["eligible"] for row in rows):
            feasible.append([plan, max(row["cost"] for row in rows),
                             max(row["finish"] for row in rows)])
    choice = min(feasible, key=lambda item: item[1], default=["hold", 0, 0])
    return dict(schedules=schedules, feasible=feasible, choice=choice)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--delay", type=int, default=1, help="Minutes from dispatch to reply")
    parser.add_argument("--timeout", type=int, default=2, help="Minutes allowed after dispatch")
    parser.add_argument("--deadline", type=int, default=4, help="Minutes from task start")
    parser.add_argument("--budget", type=int, default=4, help="Maximum total cost")
    parser.add_argument("--lang", choices=["en", "ru"], default="en")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    if min(args.delay, args.timeout, args.deadline, args.budget) < 0:
        parser.error("Times and budget must be nonnegative")
    result = compare([("ok", args.delay)], timeout=args.timeout,
                     deadline=args.deadline, budget=args.budget)
    if args.json:
        print(json.dumps(result, indent=2))
        return
    ru = args.lang == "ru"
    print("План | Отправка | Ответ | Тайм-аут | Резерв | Выпуск завершён | Цена | Допуск"
          if ru else "Plan | Sent | Reply | Timeout at | Backup | Issued | Cost | Eligible")
    for plan, (row,) in result["schedules"].items():
        fields = ("sent", "arrived", "expires", "backup_at", "finish", "cost")
        values = ["–" if row[k] is None else row[k] for k in fields]
        labels = ("нет", "да") if ru else ("no", "yes")
        print(plan, *values, labels[row["eligible"]], sep=" | ")
    print("Выбор" if ru else "Choice", result["choice"][0])


if __name__ == "__main__":
    main()
