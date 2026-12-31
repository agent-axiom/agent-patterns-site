"""One retry after a rejected edit. Replay authored replies or evaluate your own pair."""

import argparse
import json
from pathlib import Path

from compare_revisions import apply_scoped, check_sources, grade
from experiment import load
from record_paired import write_json
from reconcile_counts import compare as reconcile

MODES = ("stop", "general", "specific")
CASES = ("R4", "R1", "V1")
REPLIES = ("R4", "R1", "R3")
ALLOWED = {"explanation", "source_ids"}


def inputs():
    dataset = load("revision_cases.json")
    edits = {case["id"]: case["scoped"] for case in dataset["cases"]}
    raw = load("reconciliation_cases.json")["cases"]
    v1 = next(row for row in raw if row["id"] == "V1")
    return dataset, edits, v1


def check(dataset, edit):
    try:
        response = apply_scoped(dataset["draft"], edit, dataset["sources"])
    except ValueError as exc:
        return {"applied": False, "reason": str(exc), "response": None}
    return {"applied": True, "reason": None, "response": response}


def request(dataset, edit, mode):
    extra = sorted(set(edit) - ALLOWED)
    if mode == "general":
        feedback = "Исправьте ответ."
    elif mode == "specific" and len(extra) == 1:
        feedback = ("Уберите поле " + extra[0]
                    + ". Верните только explanation и source_ids. Сохраните объяснение и ссылки.")
    else:
        raise ValueError("Expected an R4 retry with general or specific feedback.")
    return {
        "task": "Исправьте вывод по источникам. Верните JSON с explanation и source_ids.",
        "draft": dataset["draft"],
        "sources": dataset["sources"],
        "previous": edit,
        "feedback": feedback,
    }


def attempt(case, mode, data, reply):
    dataset, edits, v1 = data
    if case == "V1":
        check_data = reconcile(v1["register"], v1["summary"])
        return {"retries": 0, "feedback": None, "checks": [],
                "data_status": check_data["results"]["stop"]["status"],
                "issues": check_data["issues"]}

    first = edits[case]
    checks = [check(dataset, first)]
    feedback = None
    if not checks[0]["applied"] and mode != "stop":
        prompt = request(dataset, first, mode)
        feedback = prompt["feedback"]
        checks.append(check(dataset, reply(prompt)))
    return {"retries": len(checks) - 1, "feedback": feedback, "checks": checks}


def assess(row, reference):
    if not row["checks"]:
        return {"status": row["data_status"], "errors": None}
    last = row["checks"][-1]
    if not last["applied"]:
        return {"status": "rejected", "errors": None}
    try:
        errors = grade(last["response"], reference)["errors"]
    except ValueError:
        # A new explanation needs independent annotation, even when its schema is valid.
        return {"status": "needs_review", "errors": None}
    return {"status": "incorrect" if errors else "correct", "errors": errors}


def compare(general="R4", specific="R1", case=None, replies=None):
    data = inputs()
    if replies is None:
        edits = data[1]
        replies = {"general": edits[general], "specific": edits[specific]}
    if not isinstance(replies, dict) or set(replies) != {"general", "specific"}:
        raise ValueError("Expected one general and one specific reply.")
    rows = {}
    for key in ([case] if case else CASES):
        rows[key] = {}
        for mode in MODES:
            # The reply is supplied by the reader or a fixture, never inferred from a score.
            rows[key][mode] = attempt(key, mode, data, lambda prompt: replies[mode])
    reference = load("revision_annotations.json")
    if "R1" in rows or "R4" in rows:
        check_sources(data[0]["sources"], reference)
    for modes in rows.values():
        for row in modes.values():
            row.update(assess(row, reference))
    return rows


def bundle():
    return {general: {specific: compare(general, specific) for specific in REPLIES}
            for general in REPLIES}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASES)
    parser.add_argument("--general", choices=REPLIES, help="reply to a general request (default R4)")
    parser.add_argument("--specific", choices=REPLIES, help="reply to a specific note (default R1)")
    parser.add_argument("--replies", type=Path, help="JSON with general and specific replies for R4")
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--prompts", action="store_true", help="print both R4 retry prompts")
    output.add_argument("--example", action="store_true", help="example JSON file for --replies")
    output.add_argument("--bundle", action="store_true", help="export all browser settings")
    output.add_argument("--json", action="store_true")
    parser.add_argument("--output", type=Path, metavar="FILE", help="save JSON to a new UTF-8 file")
    args = parser.parse_args()
    if args.output is not None and (args.output.exists() or args.output.is_symlink()):
        parser.error(f"File already exists: {args.output}")
    if args.prompts or args.bundle or args.example:
        if args.case or args.general or args.specific or args.replies:
            parser.error("--prompts, --example and --bundle are standalone commands")
        if args.prompts:
            dataset, edits, _ = inputs()
            out = {m: request(dataset, edits["R4"], m) for m in ("general", "specific")}
        elif args.example:
            edits = inputs()[1]
            out = {"general": edits["R4"], "specific": edits["R1"]}
        else:
            out = bundle()
        write_json(parser, args.output, out)
        return
    if args.replies and (args.general or args.specific or args.case not in (None, "R4")):
        parser.error("--replies replaces both R4 replies")
    try:
        if args.replies:
            replies = json.loads(args.replies.read_text(encoding="utf-8"))
            if replies is None:
                raise ValueError("Missing reply pair")
            rows = compare(case="R4", replies=replies)
        else:
            rows = compare(args.general or "R4", args.specific or "R1", args.case)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    if args.json or args.output is not None:
        write_json(parser, args.output, rows)
        return
    for key, modes in rows.items():
        print(key)
        for mode, row in modes.items():
            print(f'  {mode}: {row["status"]}, retries={row["retries"]}')
            if row["feedback"]:
                print("   ", row["feedback"])


if __name__ == "__main__":
    main()
