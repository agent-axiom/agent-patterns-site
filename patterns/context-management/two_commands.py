"""C12. Compare storage consistency with a hand-labelled dispatch sheet."""

import argparse
from copy import deepcopy
import json

from exercise import DATA, replay


# Hand-labelled after each edit, in conversation order. Never call decision()
# or reference() to generate these labels: both share the parser under test.
ONE = [
    {"Н-11": ["keep", "M03@1"], "Ф-24": ["replace", "M06@1"]},
    {"Н-11": ["keep", "M03@1"], "Ф-24": ["keep", "M04@2"]},
    {"Н-11": ["replace", "M03@2"], "Ф-24": ["keep", "M04@2"]},
]
TWO = [
    {"Н-11": ["replace", "M04@2"], "Ф-24": ["replace", "M06@1"]},
    {"Н-11": ["replace", "M04@2"], "Ф-24": ["keep", "M04@2"]},
    {"Н-11": ["replace", "M04@2"], "Ф-24": ["keep", "M04@2"]},
]


def grade(step, expected):
    actual = step["answers"]
    if actual.keys() != expected.keys():
        raise ValueError("Expected both order items")
    errors = {}
    for item, pair in expected.items():
        fields = [field for field, got, want in zip(
            ("action", "source"), actual[item], pair, strict=True
        ) if got != want]
        if fields:
            errors[item] = fields
    return dict(head=step["head"], method=step["method"], actual=actual,
                expected=expected, errors=errors)


def compare():
    original = json.loads(DATA.read_text(encoding="utf-8"))
    changed = deepcopy(original)
    changed["edits"][0]["text"] += " Н-11 — заменить."
    results = {}
    for label, case, sheet in (("one", original, ONE), ("two", changed, TWO)):
        results[label] = {}
        for policy in ("last", "history"):
            # replay checks each state against the full snapshot and raises
            # on disagreement. We evaluate comprehension only after it returns.
            run = replay(case, history=policy == "history", complete=False)
            results[label][policy] = [
                grade(step, expected)
                for step, expected in zip(run["steps"], sheet, strict=True)
            ]
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lang", choices=("en", "ru"), default="en")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    results = compare()
    if args.json:
        print(json.dumps(results, ensure_ascii=False, indent=2))
        return
    ru = args.lang == "ru"
    actions = {"keep": "оставить", "replace": "заменить", "unknown": "неизвестно"}

    def show(pair):
        action, source = pair
        return f"{actions[action] if ru else action} [{source}]"

    print("Сверка с полной историей пройдена в обоих опытах." if ru else
          "Both runs match the shared reader on the full history.")
    print("Сверка с ручной разметкой" if ru else "Comparison with manual labels")
    titles = {
        "one": "1 распоряжение" if ru else "1 instruction",
        "two": "2 распоряжения" if ru else "2 instructions",
    }
    for label, policies in results.items():
        print("M04@2 ·", titles[label])
        for policy, steps in policies.items():
            for step in steps:
                prefix = f"  {policy} · {step['head']}"
                if not step["errors"]:
                    print(prefix, "OK")
                for item in step["errors"]:
                    print(prefix, item, show(step["actual"][item]),
                          "ожидалось" if ru else "expected", show(step["expected"][item]))


if __name__ == "__main__":
    main()
