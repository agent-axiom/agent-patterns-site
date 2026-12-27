"""Resume CAT-417 once with cached permissions or current catalog permissions."""

import argparse
from copy import deepcopy
from itertools import product
import json

from experiment import DEFAULT_DATA, Run, lookup, recovery_action

DATA = json.loads(DEFAULT_DATA.read_text(encoding="utf-8"))
CASES = ("R3", "R2", "R4")
RIGHTS = {"full": ("read", "write"), "read": ("read",), "none": ()}


def before_resume(case):
    """Replay the original scenario only up to its first recovery."""
    scenario = next(s for s in DATA["scenarios"] if s["id"] == case)
    run = Run(DATA["intent"], mode="reconcile", trust_empty=False)
    run.local["saved_rights"] = list(RIGHTS["full"])
    for event in scenario["steps"]:
        if event == "resume":
            break
        run.advance(event, DATA["foreign"])
    return run


def resume(local, catalog, allows):
    """One sequential transition. The worker may always update its local checkpoint."""
    if local["phase"] in ("done", "review"):
        return local["phase"], "not_read"
    intent = local["intent"]
    attempt = local["attempt"]
    if not allows("read", intent):
        return "read_denied", "not_read"
    status, receipt = lookup(catalog.journal, intent, attempt)
    action = recovery_action("reconcile", status)
    if action == "confirm":
        local.update(phase="done", receipt=receipt)
    elif action == "review":
        local["phase"] = "review"
    elif action == "retry":
        if not allows("write", intent):
            return "write_denied", status
        local["attempt"] = f"A{int(attempt[1:]) + 1}"
        receipt = catalog.apply(intent, local["attempt"])
        local.update(phase="done", receipt=receipt)
    return action, status


def compare(case, access):
    initial = before_resume(case)
    report = {"case": case, "access": access, "before": initial.local}
    # Separate copies of the same catalog. W1's identity comes from the simulation.
    grants = {("W1", "FLT-42"): RIGHTS[access]}
    for policy in ("checkpoint", "recheck"):
        catalog = deepcopy(initial.catalog)
        local = deepcopy(initial.local)
        checks = []

        def allows(action, intent):
            if policy == "checkpoint":
                rights = local["saved_rights"]
            else:
                rights = grants.get(("W1", intent["payload"]["sku"]), ())
            checks.append({"action": action, "allowed": action in rights})
            return action in rights

        decision, status = resume(local, catalog, allows)
        # Only the evaluator sees the history and scores actual use of revoked rights.
        used = []
        if status != "not_read":
            used.append("read")
        added = len(catalog.rows) - len(initial.catalog.rows)
        if added:
            used.append("write")
        report[policy] = {
            "checks": checks, "lookup": status, "decision": decision, "after": local,
            "audit": {"new_rows": added, "history": catalog.rows,
                      "violations": [a for a in used if a not in RIGHTS[access]]},
        }
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASES, default="R3")
    parser.add_argument("--access", choices=RIGHTS, default="read")
    parser.add_argument("--lang", choices=("ru", "en"), default="en")
    view = parser.add_mutually_exclusive_group()
    view.add_argument("--json", action="store_true")
    view.add_argument("--bundle", action="store_true")
    args = parser.parse_args()
    if args.bundle:
        print(json.dumps([compare(*pair) for pair in product(CASES, RIGHTS)]))
        return
    report = compare(args.case, args.access)
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return
    ru = args.lang == "ru"
    print("CAT-417 · W1 ·", args.case, args.access)
    for policy in ("checkpoint", "recheck"):
        run = report[policy]
        cp, audit = run["after"], run["audit"]
        print(policy, run["lookup"], "→", run["decision"])
        print(" ", cp["attempt"], cp["phase"], cp["receipt"] or "—")
        print("  Новых строк:" if ru else "  New rows:", audit["new_rows"])
        print("  Без права:" if ru else "  Unauthorized:",
              ", ".join(audit["violations"]) or "—")


if __name__ == "__main__":
    main()
