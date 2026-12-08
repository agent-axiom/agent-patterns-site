"""Replay paired model revisions and compare errors on the frozen drafts."""

import argparse
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path

from compare_revisions import NUMBERS, apply_full, apply_scoped
from experiment import parse
from record_paired import CAP, MODEL, MODES, request_text, unchanged_case

ROOT = Path(__file__).resolve().parent


def response_sha256(response):
    canonical = json.dumps(response, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return sha256(canonical.encode()).hexdigest()


def apply_record(case, mode, record, max_chars):
    if record["status"] != "completed":
        return {"applied": False, "response": case["draft"], "reason": record["error"],
                "answer_chars": None}
    raw = record["raw"]
    try:
        if len(raw) > max_chars:
            raise ValueError(f"Answer exceeds the {max_chars}-character limit.")
        edit = json.loads(raw)
        if mode == "full":
            response = apply_full(edit, case["sources"])
        else:
            response = apply_scoped(case["draft"], edit, case["sources"])
    except ValueError as exc:
        return {"applied": False, "response": case["draft"], "reason": str(exc),
                "answer_chars": len(raw)}
    return {"applied": True, "response": response, "answer_chars": len(raw)}


def check_numbers(response, expected):
    found = parse(response["text"])
    errors = set()
    for field in NUMBERS:
        value = None if expected[field] is None else Decimal(expected[field])
        if found[field] != value or (field == "pp" and found["pp_unit"] != expected["pp_unit"]):
            errors.add(f"number:{field}")
    return errors


def diff_errors(before, after):
    return {
        "fixed": sorted(before - after),
        "missed": sorted(before & after),
        "introduced": sorted(after - before),
    }


def apply_run(cases, capture, common, prepare=unchanged_case):
    if (capture["calls_per_draft_per_mode"], capture["max_answer_chars"], capture["model"]) != (1, CAP, MODEL):
        raise ValueError("The capture does not use this experiment's model and budget.")
    records = {(r["id"], r["mode"]): r for r in capture["records"]}
    pairs = {(case["id"], mode) for case in cases for mode in MODES}
    if len(capture["records"]) != len(pairs) or records.keys() != pairs:
        raise ValueError("Expected exactly one record per draft and mode.")

    rows = []
    for case in cases:
        results = {}
        for mode in MODES:
            record = records[case["id"], mode]
            prepared = prepare(case, mode)
            fingerprint = sha256(request_text(common, prepared, mode).encode()).hexdigest()
            if fingerprint != record["prompt_sha256"]:
                raise ValueError(f"{case['id']}/{mode}: prompt does not match the recorded run.")
            result = apply_record(prepared, mode, record, CAP)
            results[mode] = {**result, "usage": record.get("usage")}
        rows.append({"id": case["id"], "draft": case["draft"], "results": results})
    return rows


def evaluate(rows, reference, review):
    for row in rows:
        case_id = row["id"]
        frozen = reference[case_id]
        expected = frozen["expected"]
        before = set(frozen["initial_errors"]) | check_numbers(row["draft"], expected)
        row["initial_errors"] = sorted(before)
        for mode, result in row["results"].items():
            annotation = review[case_id][mode]
            response = result["response"]
            if response_sha256(response) != annotation["sha256"]:
                raise ValueError(f"{case_id}/{mode}: review is for a different text or citations.")
            errors = set(annotation["errors"]) | check_numbers(response, expected)
            result.update(diff_errors(before, errors), errors=sorted(errors), review=annotation["reason"])

    totals = {}
    for mode in MODES:
        outcomes = [row["results"][mode] for row in rows]
        totals[mode] = {
            "drafts": len(outcomes),
            "calls": len(outcomes),
            "applied": sum(r["applied"] for r in outcomes),
            "correct": sum(not r["errors"] for r in outcomes),
            "fixed": sum(len(r["fixed"]) for r in outcomes),
            "missed": sum(len(r["missed"]) for r in outcomes),
            "introduced": sum(len(r["introduced"]) for r in outcomes),
            "reported_output_tokens": sum((r["usage"] or {}).get("output_tokens", 0) for r in outcomes),
        }
    return totals


def read_run(series="paired", prepare=unchanged_case):
    cases = (ROOT / f"{series}_cases.json").read_bytes()
    reference = (ROOT / f"{series}_reference.json").read_bytes()
    capture = json.loads((ROOT / f"{series}_records.json").read_text(encoding="utf-8"))
    if sha256(cases).hexdigest() != capture["cases_sha256"]:
        raise ValueError("The cases differ from the frozen run.")
    if sha256(reference).hexdigest() != capture["reference_sha256"]:
        raise ValueError("The reference differs from the frozen run.")
    common = (ROOT / f"{series}_prompt.txt").read_text(encoding="utf-8")
    rows = apply_run(json.loads(cases)["cases"], capture, common, prepare)
    return rows, json.loads(reference)["cases"], capture


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", help="show one case by ID")
    parser.add_argument("--json", action="store_true", help="print the full report as JSON")
    args = parser.parse_args()
    rows, reference, capture = read_run()
    if args.case is not None:
        rows = [row for row in rows if row["id"] == args.case]
        if not rows:
            parser.error(f"No matching case: {args.case}")
    review = json.loads((ROOT / "paired_review.json").read_text(encoding="utf-8"))["cases"]
    totals = evaluate(rows, reference, review)
    if args.json:
        print(json.dumps({"model": capture["model"], "max_answer_chars": CAP, "cases": rows,
                          "totals": totals}, ensure_ascii=False, indent=2))
    else:
        print(f"{capture['model']} · {CAP} characters per accepted answer · recorded replay")
        for row in rows:
            print(row["id"])
            for mode, result in row["results"].items():
                print(f"  {mode}: fixed={result['fixed']}, missed={result['missed']}, "
                      f"introduced={result['introduced']}, applied={result['applied']}")
        for mode, values in totals.items():
            print(f"{mode}: " + ", ".join(f"{key}={value}" for key, value in values.items()))


if __name__ == "__main__":
    main()
