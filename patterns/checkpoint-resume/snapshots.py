"""R2 and CAT-417. Edit the local request after a write and inspect the evidence."""

import argparse
import json
from copy import deepcopy

from exercise import TimedCatalog
from experiment import DEFAULT_DATA, Run, lookup
from fence import acquire


def recover(intent, mode, edit):
    run = Run(intent, mode, trust_empty=False)
    for event in ("commit", "crash", "publish"):
        run.advance(event, None)
    local = run.local["intent"]
    if edit:
        local["payload"]["edition"] = 4
    status = "not_read"
    if mode == "reconcile":
        status, _ = lookup(run.catalog.journal, local, "A1")
    action = run.resume()
    run.checkpoint()
    return dict(
        mode=mode, edition=local["payload"]["edition"], lookup=status,
        action=action, phase=run.local["phase"], receipt=run.local["receipt"],
        rows={row["row"]: row["payload"]["edition"] for row in run.catalog.rows},
        published=run.catalog.journal[0]["payload"]["edition"],
    )


def retry(intent, change):
    catalog = TimedCatalog(first_visible=14)
    owner = acquire("W1", 0)
    sent = deepcopy(intent)
    catalog.submit(2, owner, sent, "A2")
    request = deepcopy(sent) if change == "new" else sent
    if change != "unchanged":
        request["payload"]["edition"] = 4
    status, receipt = catalog.submit(3, owner, request, "A2")
    return dict(
        change=change, edition=request["payload"]["edition"], status=status,
        receipt=receipt, saved=catalog.keys[intent["operation"]]["payload"]["edition"],
        rows=len(catalog.rows),
    )


def compare():
    intent = json.loads(DEFAULT_DATA.read_text(encoding="utf-8"))["intent"]
    return {
        "R2": [recover(intent, "reconcile", False), recover(intent, "repeat", True),
               recover(intent, "reconcile", True)],
        "CAT-417": [retry(intent, change) for change in ("unchanged", "new", "in_place")],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    report = compare()
    if args.json:
        print(json.dumps(report, indent=2))
        return
    for row in report["R2"]:
        rows = ", ".join(f"{key}=v{value}" for key, value in row["rows"].items())
        print(f"R2 {row['mode']} v{row['edition']} · {row['lookup']} → {row['action']} · "
              f"{rows} · A1=v{row['published']} · {row['phase']}")
    for row in report["CAT-417"]:
        print(f"CAT-417 +3s {row['change']} v{row['edition']} → {row['status']} "
              f"{row['receipt'] or '—'} · saved=v{row['saved']} · rows={row['rows']}")


if __name__ == "__main__":
    main()
