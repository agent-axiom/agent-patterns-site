"""Exercise 15.13. One firing order, two eligible kilns. No network or model."""

import argparse
import json

# All cases use the same order, payload and key. Only the retry route is available.
# Minutes since the first send, target kiln, definitive rejection before enqueue.
CASES = {
    "A": (7, 1, False),
    "B": (7, 2, False),
    "C": (7, 2, True),
    "D": (8, 1, False),
}
TTL = 10
FLIGHT = 2
CHECK = 1
TIME_LEFT = 3
BUDGET = 3
SEND_COST = 2
CHECK_COST = 1


def decide(age, target, rejected, *, shared=False):
    """Choose the first step under the fixed time, budget and permission rules."""
    same_scope = target == 1 or shared
    protected = same_scope and age + FLIGHT < TTL
    if rejected or protected:
        return "retry"
    return "check"


def run(age, target, rejected, *, shared=False):
    action = decide(age, target, rejected, shared=shared)
    outcomes = []
    # The service accepted at minute 0 or irrevocably rejected before enqueue.
    # Only the simulator sees the hidden outcome. The planner has already chosen.
    for accepted in ([False] if rejected else [False, True]):
        first_scope = 1
        retry_scope = 1 if shared else target
        keys = {first_scope: TTL} if accepted else {}

        def enqueue_count(arrival):
            replay = arrival < keys.get(retry_scope, 0)
            return int(accepted) + int(not replay)

        cost = elapsed = 0
        orders = int(accepted)
        if action == "check":
            elapsed += CHECK
            cost += CHECK_COST
        # After a check the original kiln has returned a definitive status.
        if action == "retry" or not accepted:
            elapsed += FLIGHT
            cost += SEND_COST
            orders = enqueue_count(age + elapsed)
        assert orders == 1 and cost <= BUDGET and elapsed <= TIME_LEFT
        outcomes.append({
            "accepted_first": accepted,
            "orders_if_retried_now": enqueue_count(age + FLIGHT),
            "orders": orders, "cost": cost, "minutes": elapsed,
        })
    return {
        "action": action,
        "arrival_if_retried_now": age + FLIGHT,
        "worst_cost": max(row["cost"] for row in outcomes),
        "max_orders_if_retried_now": max(row["orders_if_retried_now"] for row in outcomes),
        "outcomes": outcomes,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shared", action="store_true", help="Share one key store across both kilns")
    parser.add_argument("--lang", choices=("en", "ru"), default="en")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    results = {name: run(*case, shared=args.shared) for name, case in CASES.items()}
    if args.json:
        print(json.dumps(results, indent=2))
        return
    ru = args.lang == "ru"
    if ru:
        print("Общая память ключей" if args.shared else "У каждой печи своя память ключей")
        print("Случай | Повтор прибудет в минуту | Первый шаг | Макс. расход | Макс. заявок при немедленном повторе")
    else:
        print("Shared key store" if args.shared else "One key store per kiln")
        print("Case | Arrival, min | First step | Max cost | Max orders with immediate retry")
    for name, row in results.items():
        action = row["action"]
        if ru:
            name = dict(zip("ABCD", "АБВГ"))[name]
            action = {"retry": "повторить", "check": "сверить"}[action]
        print(name, row["arrival_if_retried_now"], action, row["worst_cost"],
              row["max_orders_if_retried_now"], sep=" | ")


if __name__ == "__main__":
    main()
