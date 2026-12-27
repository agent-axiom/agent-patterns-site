"""Replay full revision and deterministic recalculation followed by a scoped edit."""

import argparse
import json
from pathlib import Path

from experiment import arithmetic_correction
from paired_revisions import check_numbers, diff_errors, evaluate, read_run
from record_paired import CAP, MODES, ROOT, capture_run, write_json

SERIES = "recalculation"


def prepare_case(case, mode):
    if mode == "full":
        return case
    draft = case["draft"]
    counts = case["counts"]
    table = {
        period: {"orders": counts[f"orders_{period}"], "returns": counts[f"returns_{period}"]}
        for period in ("before", "after")
    }
    text = arithmetic_correction({"draft": draft["text"], "table": table})
    return {**case, "draft": {**draft, "text": text}}


def totals_citation_errors(response, source):
    return set() if source in response["source_ids"] else {"citation:verified-totals"}


def metrics_by_kind(deltas):
    metrics = {}
    for kind, numeric in (("numbers", True), ("explanation_and_sources", False)):
        metrics[kind] = {
            field: sum(
                label.startswith("number:") == numeric
                for delta in deltas
                for label in delta[field]
            )
            for field in ("fixed", "missed", "introduced")
        }
    return metrics


def review_with_totals_source(rows, cases, review):
    annotations = {}
    for row in rows:
        case_id = row["id"]
        totals_source = cases[case_id]["totals_source"]
        if totals_citation_errors(row["draft"], totals_source):
            raise ValueError(f"{case_id}: the initial numerical claims need a totals source.")
        annotations[case_id] = {}
        for mode, result in row["results"].items():
            annotation = review[case_id][mode]
            missing_citation = totals_citation_errors(result["response"], totals_source)
            errors = sorted(set(annotation["errors"]) | missing_citation)
            annotations[case_id][mode] = {**annotation, "errors": errors}
    return annotations


def add_intermediate_results(rows, cases, reference):
    for row in rows:
        case_id = row["id"]
        corrected = prepare_case(cases[case_id], "scoped")["draft"]
        frozen = reference[case_id]
        # Only the numeric fields have changed at this stage.
        remaining = set(frozen["initial_errors"]) | check_numbers(corrected, frozen["expected"])
        row["after_recalculation"] = {
            "response": corrected,
            "errors": sorted(remaining),
            **diff_errors(set(row["initial_errors"]), remaining),
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    targets = parser.add_mutually_exclusive_group()
    targets.add_argument("--case", help="replay just one case by ID")
    targets.add_argument("--record", action="store_true", help="capture fresh replies using Codex CLI")
    parser.add_argument("--jobs", type=int, choices=range(1, 5), default=2)
    parser.add_argument("--json", action="store_true", help="print the replay as JSON")
    parser.add_argument("--output", type=Path, metavar="FILE", help="save JSON to a new UTF-8 file")
    args = parser.parse_args()
    if args.output is not None and (args.output.exists() or args.output.is_symlink()):
        parser.error(f"File already exists: {args.output}")
    if args.record:
        write_json(parser, args.output, capture_run(SERIES, args.jobs, prepare_case))
        return

    rows, reference, capture = read_run(SERIES, prepare_case)
    if args.case is not None:
        rows = [row for row in rows if row["id"] == args.case]
        if not rows:
            parser.error(f"No matching case: {args.case}")
    case_data = json.loads((ROOT / f"{SERIES}_cases.json").read_text(encoding="utf-8"))
    cases = {case["id"]: case for case in case_data["cases"]}
    semantic_review = json.loads((ROOT / f"{SERIES}_review.json").read_text(encoding="utf-8"))["cases"]
    review = review_with_totals_source(rows, cases, semantic_review)
    totals = evaluate(rows, reference, review)
    add_intermediate_results(rows, cases, reference)
    breakdown = {
        "recalculation_only": metrics_by_kind([row["after_recalculation"] for row in rows])
    }
    for mode in MODES:
        breakdown[mode] = metrics_by_kind([row["results"][mode] for row in rows])

    if args.json or args.output is not None:
        write_json(parser, args.output, {
            "model": capture["model"], "max_answer_chars": CAP, "cases": rows,
            "totals": totals, "breakdown": breakdown,
        })
        return
    print(f"{capture['model']} · {CAP} characters per accepted answer · recorded replay")
    for mode, kinds in breakdown.items():
        print(f"{mode}:")
        for kind, values in kinds.items():
            print(f"  {kind}: " + ", ".join(f"{key}={value}" for key, value in values.items()))
        if mode in totals:
            print("  " + ", ".join(f"{key}={value}" for key, value in totals[mode].items()))


if __name__ == "__main__":
    main()
