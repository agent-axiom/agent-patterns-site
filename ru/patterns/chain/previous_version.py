"""Compare undoing one edit with asking which earlier order the customer meant."""

import argparse
import json
from pathlib import Path

import chain
from late_correction import CASES, extract_fields


REQUEST = "Верните предыдущий вариант"
# M5 is a selection from the versions offered to the customer, or no reply.
CUSTOMER_REPLIES = {"R1": "M2", "R2": "M1", "R3": None}

# Held by the evaluator. There is no labeled target for the silent customer.
EXPECTED_SELECTION = {
    "R1": ("M2", {"layout": "M-207", "size": "A4", "copies": 80}),
    "R2": ("M1", {"layout": "M-207", "size": "A4", "copies": 120}),
    "R3": None,
}


def order_versions():
    messages = CASES["L1"]
    versions = []
    for index, message in enumerate(messages):
        state = extract_fields(messages[: index + 1], chain.FIELDS)
        fields = {name: item["value"] for name, item in state.items()}
        versions.append((message.id, fields))
    return versions


def prepare_draft(version, policy):
    version_id, fields = version
    validation = chain.validate_fields(fields, policy)
    return {
        "status": "draft_ready", "version": version_id, "fields": fields,
        "draft": chain.render_reply(fields, validation),
    }


def automatic(versions, policy):
    draft = prepare_draft(versions[-2], policy)
    return {**draft, "questions": 0, "question": None, "answer": None}


def offered_versions(versions):
    return list(reversed(versions[:-1]))


def ask(versions, policy, get_customer_reply):
    candidates = offered_versions(versions)
    labels = [
        f"{fields['layout']}, {fields['size']}, {fields['copies']} экз. ({version_id})"
        for version_id, fields in candidates
    ]
    question = "Какой вариант вернуть: " + " или ".join(labels) + "?"
    answer = get_customer_reply(question)
    exchange = {"questions": 1, "question": question, "answer": answer}
    for version_id, fields in candidates:
        if answer == version_id:
            return {**prepare_draft((version_id, fields), policy), **exchange}
    current_id, current_fields = versions[-1]
    return {
        "status": "awaiting_choice", "version": current_id, "fields": current_fields,
        "draft": None, **exchange,
    }


def assess(result, target):
    if result["status"] == "awaiting_choice":
        return "pending"
    if target is None:
        return "unconfirmed"
    return "match" if (result["version"], result["fields"]) == target else "mismatch"


def compare(case_id, versions, policy):
    # Only the question branch can receive M5. Automatic undo always sees M1–M4.
    runs = {
        "auto": automatic(versions, policy),
        "ask": ask(versions, policy, lambda question: CUSTOMER_REPLIES[case_id]),
    }
    for result in runs.values():
        result["assessment"] = assess(result, EXPECTED_SELECTION[case_id])
    return runs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CUSTOMER_REPLIES, help="show a single case")
    parser.add_argument("--json", action="store_true", help="print both traces as JSON")
    args = parser.parse_args()
    policy = chain.read_object(Path(chain.__file__).with_name("policy.json"))
    chain.check_policy(policy)
    versions = order_versions()
    cases = [args.case] if args.case else CUSTOMER_REPLIES
    report = {case_id: compare(case_id, versions, policy) for case_id in cases}
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        for case_id, runs in report.items():
            print(f"\n{case_id} | M4: {REQUEST}")
            for strategy, result in runs.items():
                print(f"  {strategy}: {result['status']}, {result['version']}, "
                      f"questions={result['questions']}, {result['assessment']}")
                if result["question"]:
                    print(f"    {result['question']} Ответ: {result['answer'] or 'нет ответа'}")
                print(f"    Черновик: {result['draft'] or '—'}")


if __name__ == "__main__":
    main()
