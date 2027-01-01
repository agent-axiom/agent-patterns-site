"""Chapters 1 and 7. A virtual timetable in minutes, with no real calls or sleeps."""

import argparse
import json

HALL_READY = 2  # The hall check always starts at task time zero.
ISSUE_TIME = 1
PLANS = ("S", "P", "R")  # Also the tie-break order.


def within_limits(finish, cost, deadline, budget):
    return finish is not None and finish <= deadline and cost <= budget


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
    eligible = within_limits(finish, cost, deadline, budget)
    return dict(sent=sent, arrived=arrived, expires=expires, backup_at=backup_at,
                finish=finish, cost=cost, eligible=eligible)


def compare(outcomes, *, timeout=2, deadline=4, budget=4, reserve=True):
    """Choose one plan in advance. It must work in every supplied scenario."""
    outcomes = list(outcomes)
    if not outcomes:
        raise ValueError("Supply at least one scenario")
    schedules = {}
    for plan in PLANS:
        rows = [schedule(plan, status, delay, timeout=timeout, deadline=deadline,
                         budget=budget, reserve=reserve) for status, delay in outcomes]
        schedules[plan] = rows
    return select_plan(schedules)


def select_plan(schedules):
    """Rank only plans that meet both limits for every possible reply."""
    feasible = []
    for plan in PLANS:
        rows = schedules[plan]
        if all(row["eligible"] for row in rows):
            feasible.append([plan, max(row["cost"] for row in rows),
                             max(row["finish"] for row in rows)])
    choice = min(feasible, key=lambda item: item[1], default=["hold", 0, 0])
    return dict(schedules=schedules, feasible=feasible, choice=choice)


def deadline_pair(delays, *, deadline=4):
    """Run the same forecasts twice. Only the task deadline can move in the faulty rule."""
    outcomes = [("ok", delay) for delay in delays]
    budget = 4
    fixed = compare(outcomes, deadline=deadline, budget=budget)
    faulty = {}
    for plan, rows in fixed["schedules"].items():
        faulty[plan] = []
        for row in rows:
            # Deliberate defect: give back the time spent before dispatch.
            wrong_limit = deadline + (row["sent"] or 0)
            eligible = within_limits(row["finish"], row["cost"], wrong_limit, budget)
            faulty[plan].append(dict(row, eligible=eligible))
    return {"fixed": fixed, "restarted": select_plan(faulty)}


def show_pair(deadline, lang, as_json):
    tests = {"base": [1], "A": [1, 0], "B": [1, 2]}
    rows = {key: {"delays": delays, **deadline_pair(delays, deadline=deadline)}
            for key, delays in tests.items()}
    if as_json:
        print(json.dumps(rows, indent=2))
        return
    ru = lang == "ru"
    print("Срок от начала задачи, мин" if ru else "Deadline from task start, min", deadline)
    print("Тест | Задержки | Выпуск S | Выпуск P | От старта | Ошибка отсчёта от отправки"
          if ru else "Test | Delays | S issued | P issued | From start | Wrongly from dispatch")
    for name, row in rows.items():
        schedules = row["fixed"]["schedules"]
        times = [", ".join(str(item["finish"]) for item in schedules[p]) for p in ("S", "P")]
        label = "Первый" if ru and name == "base" else name
        print(label, ", ".join(map(str, row["delays"])), *times,
              row["fixed"]["choice"][0], row["restarted"]["choice"][0], sep=" | ")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--pair", action="store_true",
                      help="Compare two test sets with a deliberately restarted task clock")
    mode.add_argument("--delay", type=int, default=1, help="Minutes from dispatch to reply")
    parser.add_argument("--timeout", type=int, default=2, help="Minutes allowed after dispatch")
    parser.add_argument("--deadline", type=int, default=4, help="Minutes from task start")
    parser.add_argument("--budget", type=int, default=4, help="Maximum total cost")
    parser.add_argument("--lang", choices=["en", "ru"], default="en")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    if min(args.delay, args.timeout, args.deadline, args.budget) < 0:
        parser.error("Times and budget must be nonnegative")
    if args.pair:
        if args.timeout != 2 or args.budget != 4:
            parser.error("--pair requires a timeout of 2 and a budget of 4")
        show_pair(args.deadline, args.lang, args.json)
        return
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
