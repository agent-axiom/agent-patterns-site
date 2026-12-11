"""Choose how to handle each store's correction. All events are simulated."""

import argparse
import json

import delivery_status
from experiment import ROOT
from same_key import Provider, RETENTION_MINUTES

NOW = 12
STORES = {
    "A": (0, "delivered_unread"),
    "B": (7, "failed"),
    "C": (7, "unknown"),
    "D": (2, "unknown"),
    "E": (1, "unknown"),
}
ACTIONS = (
    "skip", "hold", "check", "same_key", "new_key",
    "check+same_key", "check+new_key", "check+hold", "check+skip",
)

# The provider's actual deliveries and the observable receipt history differ.
ACCEPTED = {"A", "C", "D", "E"}
HISTORY = {
    "A-1": "delivered", "B-1": "failed", "C-1": "unknown",
    "D-1": "unknown", "E-1": "delivered",
}


def choose(status, age):
    if status == "delivered":
        return "skip"
    if status == "failed" or age < RETENTION_MINUTES:
        return "same_key"
    return "hold"


def replay(row, correction_id, payload, action):
    store = row["store"]
    key = f"{correction_id}:{store}"
    first = {"attempt_id": f"{store}-1", "key": key, "correction_id": correction_id}
    trace = [{"event": "initial", **first, "at": row["first_at"], "status": row["initial"]}]

    # Each store has an isolated replay, so delivery IDs are local to the store.
    provider = Provider()
    original_id = None
    if store in ACCEPTED:
        _, original_id = provider.submit(store, key, payload, now=row["first_at"])

    status = "delivered" if row["initial"] == "delivered_unread" else row["initial"]
    check = (status == "unknown") if action is None else action.startswith("check")
    if check:
        status = HISTORY[first["attempt_id"]]
        trace.append({"event": "lookup", **first, "at": NOW, "status": status})
    if action is None:
        step = choose(status, row["age"])
        action = f"check+{step}" if check else step
    else:
        # A reader's explicit choice is replayed even if it creates a duplicate.
        step = action.split("+")[-1]
    trace.append({"event": "decision", "at": NOW, "action": action})

    retry = step in ("same_key", "new_key")
    if retry:
        retry_key = key if step == "same_key" else f"{key}:retry"
        second = {"attempt_id": f"{store}-2", "key": retry_key, "correction_id": correction_id}
        trace.append({"event": "resend", **second, "at": NOW})
        outcome, delivery_id = provider.submit(store, retry_key, payload, now=NOW)
        status = "delivered"
        trace.append({
            "event": "receipt", **second, "at": NOW, "status": status,
            "outcome": outcome, "delivery_id": delivery_id,
        })
    return {
        **row, "action": action, "lookups": int(check), "retries": int(retry),
        "status": status, "trace": trace,
        "measurement": {
            "original_delivered": original_id is not None, "original_delivery_id": original_id,
            "copies": provider.copies, "duplicates": max(0, provider.copies - 1),
        },
    }


def compare(data, stores, action=None, brief=False):
    message = delivery_status.compare(data, cases=(), policies=())
    inputs = []
    for store in stores:
        at, initial = STORES[store]
        inputs.append({"store": store, "first_at": at, "age": NOW - at, "initial": initial})
    result = {
        "case": message["case"], "reads": message["reads"],
        "correction_id": message["correction_id"], "correction": message["correction"],
        "now": NOW, "retention_minutes": RETENTION_MINUTES, "results": inputs,
    }
    if brief:
        return result
    rows = [replay(row, message["correction_id"], message["correction"], action) for row in inputs]
    result["results"] = rows
    result["summary"] = {
        "stores": len(rows),
        "lookups": sum(row["lookups"] for row in rows),
        "retries": sum(row["retries"] for row in rows),
        "confirmed": sum(row["status"] == "delivered" for row in rows),
        "copies": sum(row["measurement"]["copies"] for row in rows),
        "recipients": sum(row["measurement"]["copies"] > 0 for row in rows),
        "duplicates": sum(row["measurement"]["duplicates"] for row in rows),
    }
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--store", choices=STORES)
    parser.add_argument("--action", choices=ACTIONS, help="override the plan for one store")
    parser.add_argument("--brief", action="store_true", help="show only decision inputs")
    parser.add_argument("--json", action="store_true", help="use JSON, with delivery IDs local to each store")
    args = parser.parse_args()
    if args.action and not args.store:
        parser.error("--action requires --store")
    data = json.loads((ROOT / "data.json").read_text(encoding="utf-8"))
    stores = [args.store] if args.store else STORES
    result = compare(data, stores, args.action, args.brief)
    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return
    print(f"Correction {result['correction_id']}. Now t={NOW} min. Key retention: {RETENTION_MINUTES} min.")
    for row in result["results"]:
        if args.brief:
            print(f"{row['store']}: sent t={row['first_at']}, age={row['age']}, status={row['initial']}")
        elif args.action == "check":
            for event in row["trace"]:
                if event["event"] in ("initial", "lookup"):
                    print(
                        f"t={event['at']} {event['event']} {event['attempt_id']}: "
                        f"status={event['status']}"
                    )
        else:
            measured = row["measurement"]
            print(
                f"{row['store']}: {row['action']}, status={row['status']} | "
                f"copies={measured['copies']}, duplicates={measured['duplicates']}"
            )
    if not args.brief and args.action != "check":
        print(", ".join(f"{key}={value}" for key, value in result["summary"].items()))


if __name__ == "__main__":
    main()
