"""Chapter 17. Verify the first delivery of a job's files to an archive."""

import argparse
import json

FAILURES = ("E2", "E3", "E4", "E5")
FAULTS = ("pairs", "copies", "history", "prior")


def token(value):
    return type(value) is str and value != "" and not any(c.isspace() for c in value)


def table(rows, width):
    return type(rows) is list and all(
        type(row) is list and len(row) == width and all(map(token, row)) for row in rows
    )


def snapshot(rows):
    """Index the registry by row ID. Do not let duplicate IDs overwrite evidence."""
    if not table(rows, 3):
        return None
    index = {number: (job, item) for number, job, item in rows}
    return index if len(index) == len(rows) else None


def _check(case, fault):
    """Use fault=None for the full check. Each named fault weakens one check."""
    if type(case) is not dict:
        return False
    job, items, slip = case.get("job"), case.get("items"), case.get("slip")
    if not token(job) or type(items) is not list or not items or not all(map(token, items)):
        return False
    if len(set(items)) != len(items) or not table(slip, 2):
        return False

    before, after = snapshot(case.get("before")), snapshot(case.get("after"))
    if before is None or after is None:
        return False
    if fault != "prior" and any(owner == job for owner, item in before.values()):
        return False
    if fault != "history" and any(after.get(number) != row for number, row in before.items()):
        return False

    # No concurrent writers. Derive every expected pair independently of the manifest.
    added = after.keys() - before.keys()
    if sorted(after[n] for n in added) != sorted((job, item) for item in items):
        return False
    expected = [(after[n][1], n) for n in added]
    actual = [tuple(row) for row in slip]
    if fault == "pairs":  # Comparing columns separately loses the links.
        return (sorted(item for item, n in actual) == sorted(items)
                and sorted(n for item, n in actual) == sorted(added))
    if fault == "copies":  # A set silently discards identical rows.
        return set(actual) == set(expected)
    return sorted(actual) == sorted(expected)


def verify(case):
    return _check(case, None)


def example(label):
    """Each change starts from the same successful transfer."""
    before = [["1", "A", "X"]]
    after = [["1", "A", "X"], ["2", "T", "X"], ["3", "T", "Y"]]
    slip = [["X", "2"], ["Y", "3"]]
    if label == "E2":
        slip = [["Y", "2"], ["X", "3"]]
    elif label == "E3":
        slip.append(["X", "2"])
    elif label == "E4":
        after[0][2] = "Z"
    elif label == "E5":
        before[0][1] = after[0][1] = "T"
    elif label != "E1":
        raise ValueError("Unknown example")
    return dict(id=label, job="T", items=["X", "Y"], before=before, after=after, slip=slip)


def bundle(pick=None):
    cases = []
    for label in ("E1", pick) if pick else ("E1", *FAILURES):
        case = example(label)
        accept = verify(case)
        missed_by = [fault for fault in FAULTS if _check(case, fault) and not accept]
        cases.append(dict(case, accept=accept, missed_by=missed_by))
    baseline = example("E1")
    reordered = all(verify({**baseline, key: baseline[key][::-1]}) for key in ("after", "slip"))
    return dict(cases=cases, reordered=reordered)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lang", choices=("ru", "en"), default="en")
    parser.add_argument("--pick", choices=FAILURES, help="Compare one failure with E1")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--json", action="store_true")
    mode.add_argument("--bundle", action="store_true", help="Export all cases for the offline workbook")
    args = parser.parse_args()
    if args.bundle and args.pick:
        parser.error("--bundle always includes all cases. Use --json with --pick.")
    result = bundle(args.pick)
    if args.json or args.bundle:
        print(json.dumps(result, indent=2 if args.json else None))
        return

    ru = args.lang == "ru"
    defects = ({
        "pairs": "сравнение двух столбцов по отдельности",
        "copies": "потеря повторов при сравнении множеств",
        "history": "пропуск проверки старых строк",
        "prior": "пропуск проверки новизны поручения",
    } if ru else {
        "pairs": "comparing the two columns separately",
        "copies": "losing duplicates by comparing sets",
        "history": "skipping the check on old rows",
        "prior": "skipping the check for a pre-existing job",
    })
    verdict = ("отказ", "зачёт") if ru else ("reject", "accept")
    print("Тест | Вердикт | Что выявил тест" if ru else "Test | Verdict | Fault exposed")
    exposed = set()
    for case in result["cases"]:
        exposed.update(case["missed_by"])
        faults = ", ".join(defects[key] for key in case["missed_by"])
        print(case["id"], verdict[case["accept"]], faults or "—", sep=" | ")
    print(f"Обнаружено ошибок проверки: {len(exposed)} из {len(FAULTS)}" if ru
          else f"Checker faults exposed: {len(exposed)} of {len(FAULTS)}")
    hidden = [defects[key] for key in FAULTS if key not in exposed]
    if hidden:
        print("Остались незамеченными" if ru else "Still undetected", *hidden, sep=" | ")
    print("Перестановка строк E1" if ru else "E1 with reordered rows", verdict[result["reordered"]], sep=" | ")


if __name__ == "__main__":
    main()
