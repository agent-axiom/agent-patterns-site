"""Who can supply the missing evidence? Replay support's view of file F52."""

import argparse
import json

from experiment import DEFAULT_DATA
from handback import CASES as RETURNS
from handback import compare

# Each observation becomes visible only after the corresponding action.
# "granted" is a decision for support, this ticket and this file only.
CASES = {
    "H16": ("complete",),
    "H18": ("denied", "granted", "complete"),
    "H19": ("cropped",),
    "H20": ("denied", "granted", "cropped"),
    "H21": ("denied", "restricted"),
    "H22": ("timeout",),
}


def decide(observation, policy):
    if observation == "complete":
        return "ready"
    if observation == "cropped":
        return "ask_full_page"
    if policy == "resend":
        return "ask_again"
    if observation == "denied":
        return "check_access"
    return "pending"


def steps(events, policy):
    """Read one observation at a time, without looking ahead to the next action."""
    if policy not in ("resend", "inspect"):
        raise ValueError(policy)
    events = iter(events)
    result = next(events, "unknown")
    decision = decide(result, policy)
    yield "open", result, decision
    if decision != "check_access":
        return

    permission = next(events, "unknown")
    action = {"granted": "reopen", "restricted": "policy_review"}.get(permission, "pending")
    yield "check_access", permission, action
    if action == "reopen":
        result = next(events, "unknown")
        decision = decide(result, policy)
        if decision == "check_access":  # One access review per run.
            decision = "pending"
        yield "reopen", result, decision


def replay(events, policy, first=False):
    trace = []
    for action, observation, decision in steps(events, policy):
        trace.append([action, observation])
        if first:
            break
    return {
        "trace": trace,
        "decision": decision,
        "customer_request": decision in ("ask_again", "ask_full_page"),
        "ready": decision == "ready",
    }


def run(data, case, first=False):
    returned = compare(data, RETURNS["H16"])["with_results"]
    page = returned["known"]["signed_page"]
    return {
        "ticket": data["ticket"],
        "owner": returned["owner"],
        "page": page,
        "waybill": returned["known"]["waybill"]["value"],
        "finding": returned["finding"],
        "runs": {
            policy: replay(CASES[case], policy, first)
            for policy in ("resend", "inspect")
        },
    }


LABELS = {
    "ready": ("Пакет готов", "Packet ready"),
    "ask_again": ("Пришлите снимок ещё раз", "Please resend the photo"),
    "ask_full_page": (
        "Пришлите страницу целиком, чтобы была видна подпись",
        "Please photograph the whole page so the signature is visible",
    ),
    "check_access": ("Запросить проверку прав", "Request an access review"),
    "policy_review": (
        "Передать вопрос о правах ответственному",
        "Escalate the restriction",
    ),
    "pending": ("Дождаться сверки внутри службы", "Await internal review"),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASES)
    parser.add_argument(
        "--first", action="store_true", help="Stop after the first observation"
    )
    parser.add_argument("--lang", choices=("en", "ru"), default="en")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    data = json.loads(DEFAULT_DATA.read_text(encoding="utf-8"))
    results = {
        case: run(data, case, args.first)
        for case in CASES
        if not args.case or case == args.case
    }
    if args.json:
        print(json.dumps(results, ensure_ascii=False, indent=2))
        return
    for case, result in results.items():
        print(case, result["owner"], result["page"]["file"])
        for policy, branch in result["runs"].items():
            trail = " → ".join(value for _, value in branch["trace"])
            text = LABELS[branch["decision"]][0 if args.lang == "ru" else 1]
            print(f"  {policy:<7} {trail} · {text}")


if __name__ == "__main__":
    main()
