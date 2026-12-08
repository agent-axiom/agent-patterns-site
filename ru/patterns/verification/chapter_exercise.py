"""Try three editorial decisions on K1 and check their effects offline."""

import argparse
from hashlib import sha256
import json

from experiment import arithmetic_correction, load
from paired_revisions import apply_record, check_numbers, response_sha256
from reconcile_counts import compare
from record_paired import CAP, ROOT, request_text


def editor_input(case, draft):
    return {"id": case["id"], "draft": draft, "sources": case["sources"]}


def replay_editor(case, draft, capture):
    prepared = editor_input(case, draft)
    common = (ROOT / "paired_prompt.txt").read_text(encoding="utf-8")
    fingerprint = sha256(request_text(common, prepared, "scoped").encode()).hexdigest()
    record = capture["record"]
    if (record["id"], record["mode"], record["prompt_sha256"]) != (case["id"], "scoped", fingerprint):
        return draft, {"status": "needs_review", "reason": "The input has changed since recording."}
    result = apply_record(prepared, "scoped", record, CAP)
    if not result["applied"]:
        return draft, {"status": "rejected", "reason": result["reason"]}
    response = result["response"]
    review = capture["review"]
    if response_sha256(response) != review["sha256"] or review["errors"]:
        return draft, {"status": "needs_review", "reason": "The applied edit needs a passing evidence review."}
    supplied_data = {key: prepared[key] for key in ("draft", "sources")}
    return response, {"status": "reviewed", "input": supplied_data, "reason": review.get("reason")}


def evaluate(case, after, capture, *, figures, explanation, north):
    overall = case["overall"]
    verified = compare(overall["register"], overall["summary"])["results"]["stop"]
    draft = case["draft"]
    errors = ["overall_totals_unverified"]
    if verified["status"] == "verified":
        if figures == "recalculate":
            corrected = arithmetic_correction({"draft": draft["text"], "table": overall["register"]})
            draft = {**draft, "text": corrected}
        expected = {**verified["figures"], "pp_unit": "п. п."}
        errors = sorted(check_numbers(draft, expected))

    editor = {"status": "unreviewed"}
    if explanation == "edit":
        if errors:
            editor = {"status": "waiting_for_verified_figures"}
        else:
            draft, editor = replay_editor(case, draft, capture)

    snapshot = case["north"] if after is None else after["north"]
    comparison = compare(snapshot["register"], snapshot["summary"])
    mode = "assumption" if north == "assume" else "stop"
    warehouse = {**comparison["results"][mode], "issues": comparison["issues"]}
    if after is not None:
        warehouse["resolution"] = after["resolution"]

    status = "draft_only"
    if not errors and editor["status"] == "reviewed":
        status = "ready" if warehouse["status"] == "verified" else "partial"

    return {
        "id": case["id"], "status": status,
        "overall": {"draft": draft, "figure_errors": errors, "editor": editor},
        "north": warehouse,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--figures", choices=("keep", "recalculate"), required=True)
    parser.add_argument("--explanation", choices=("keep", "edit"), required=True)
    parser.add_argument("--north", choices=("assume", "stop"), required=True)
    parser.add_argument("--after-check", action="store_true", help="use the new audited warehouse snapshot")
    parser.add_argument("--json", action="store_true", help="include all evidence checks and decisions")
    args = parser.parse_args()
    case = load("chapter_exercise_case.json")
    after = load("chapter_exercise_after.json") if args.after_check else None
    capture = load("chapter_exercise_edit.json") if args.explanation == "edit" else None
    result = evaluate(case, after, capture, figures=args.figures, explanation=args.explanation, north=args.north)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return
    overall, warehouse = result["overall"], result["north"]
    print(f"{result['id']}: {result['status']}")
    print(f"Overall: figure_errors={overall['figure_errors']}; editor={overall['editor']['status']}")
    print(overall["draft"]["text"])
    print(f"North: {warehouse['status']}; figures={warehouse['figures']}")


if __name__ == "__main__":
    main()
