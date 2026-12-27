"""Score the same answers twice. Run next to baseline.py, no model needed."""
import argparse
import json
from pathlib import Path
import re
import sys

from baseline import ANSWER_FIELDS, evaluate, format_errors, read_object, write_json

ROOT = Path(__file__).resolve().parent
REFUSAL = {"status": "insufficient", "value": None, "evidence": []}


def examples(lang):
    pairs = read_object(ROOT / "pairs.json")
    questions = {k: v["question"][lang] for k, v in pairs.items()}
    expected = {
        k: {"status": v["status"], "value": v["value"],
            "evidence": v["evidence"], "why": v["why"][lang]}
        for k, v in pairs.items()
    }
    return questions, expected, read_object(ROOT / "answers.json")


def create(folder, lang):
    questions, expected, answers = examples(lang)
    folder.mkdir()  # Never replace the reader's edits.
    for name, obj in (("questions", questions), ("expected", expected), ("answers", answers)):
        (folder / f"{name}.json").write_text(
            json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    (folder / "document.txt").write_bytes((ROOT / "document.txt").read_bytes())


def validate(questions, expected, answers, guide):
    paragraphs = re.findall(r"^\[([1-9][0-9]*)\][ \t]+\S", guide, re.M)
    if not paragraphs or len(set(paragraphs)) != len(paragraphs):
        raise ValueError("document.txt: use unique numbered lines, e.g. [1] Text")
    if not questions:
        raise ValueError("questions.json: empty")
    for name, data in (("expected", expected), ("answers", answers)):
        missing, extra = questions.keys() - data.keys(), data.keys() - questions.keys()
        if missing or extra:
            raise ValueError(f"{name}.json: missing={sorted(missing)}, extra={sorted(extra)}")
    for key, question in questions.items():
        if not key.strip() or not isinstance(question, str) or not question.strip():
            raise ValueError(f"questions.json: {key!r}")
        row = expected[key]
        if (not isinstance(row, dict) or row.keys() != ANSWER_FIELDS | {"why"}
                or not isinstance(row["why"], str) or not row["why"].strip()
                or format_errors({k: row[k] for k in ANSWER_FIELDS})
                or not set(row["evidence"]).issubset(paragraphs)):
            raise ValueError(f"expected.json: {key}")


def score(answers, expected):
    results = {}
    for key, answer in answers.items():
        gold = expected[key]
        # Only the strict check inspects the citations.
        value_ok = (isinstance(answer, dict) and "value" in answer
                    and answer.get("status") == gold["status"]
                    and answer["value"] == gold["value"])
        check = evaluate(json.dumps(answer, ensure_ascii=False), gold)
        strict_ok = check["outcome"] == "pass"
        if check["response"] is None or format_errors(answer):
            reason = "format"
        elif not value_ok:
            reason = "answer"
        elif strict_ok:
            reason = "ok"
        else:
            reason = "evidence"
        results[key] = dict(value_ok=value_ok, strict_ok=strict_ok, reason=reason,
                            answer=answer, expected=gold)
    return dict(total=len(results), value=sum(r["value_ok"] for r in results.values()),
                strict=sum(r["strict_ok"] for r in results.values()), results=results)


def display(*parts):
    """Keep the screen summary readable on legacy terminals, without editing the data."""
    text = " ".join(map(str, parts))
    try:
        print(text)
    except UnicodeEncodeError:
        text = text.replace("→", "->").replace("−", "-")
        print(text.encode(sys.stdout.encoding, "backslashreplace").decode(sys.stdout.encoding))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lang", choices=("en", "ru"), default="en")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--init", type=Path, metavar="NEW_DIR")
    action.add_argument("--folder", type=Path)
    parser.add_argument("--abstain", action="store_true")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--output", type=Path, metavar="FILE", help="save JSON to a new UTF-8 file")
    args = parser.parse_args()
    if args.output is not None and (args.output.exists() or args.output.is_symlink()):
        parser.error(f"File already exists: {args.output}")
    if args.init and (args.abstain or args.json or args.output is not None):
        parser.error("--init creates files only")
    try:
        if args.init:
            create(args.init, args.lang)
            print(args.init)
            return 0
        if args.folder:
            questions, expected, answers = (
                read_object(args.folder / name)
                for name in ("questions.json", "expected.json", "answers.json")
            )
        else:
            questions, expected, answers = examples(args.lang)
        guide = ((args.folder or ROOT) / "document.txt").read_text(encoding="utf-8")
        validate(questions, expected, answers, guide)
        if args.abstain:
            answers = dict.fromkeys(questions, REFUSAL)
        report = score(answers, expected)
    except (ValueError, OSError) as exc:
        print(exc, file=sys.stderr)
        return 2
    if args.json or args.output is not None:
        write_json(parser, args.output, report)
    else:
        for key, row in report["results"].items():
            display(key, questions[key], "→", row["reason"])
            if not row["strict_ok"]:
                display("  ", json.dumps(row["answer"], ensure_ascii=False))
                display("  ", row["expected"]["evidence"], row["expected"]["why"])
        n = report["total"]
        print(f"value={report['value']}/{n}  strict={report['strict']}/{n}")
    return 0  # This is a comparison, including intentionally incorrect answers.


if __name__ == "__main__":
    sys.exit(main())
