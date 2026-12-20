"""N-131. Compare two historical views with an independent dispatch log."""

import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory

from experiment import DEFAULT_DATA, decision, from_db, ingest
from preference import SCENARIO

FIXTURE = Path(__file__).with_suffix(".json")
CASES = ("receipt", "missing", "alternate")


def resolve(db, order, as_of, *, replace=True):
    visible = from_db(db, order["client"], as_of)
    replaced = {e["replaces"] for e in visible
                if "replaces" in e}
    active = visible
    if replace:
        active = [e for e in visible
                  if e["id"] not in replaced]
    answer = decision(active, order, "scoped")
    return {
        "as_of": as_of,
        "format": answer["format"],
        "source": answer["source"],
        "excluded": sorted(replaced) if replace else [],
        "trace": answer["trace"],
    }


def reconcile(order, journal, then, now):
    # Each row is a confirmed dispatch, not a request to send.
    matches = [r for r in journal
               if r["client"] == order["client"] and r["order"] == order["id"]]
    receipt = matches[0] if len(matches) == 1 else None
    return {
        "status": "sent" if receipt else ("multiple" if matches else "unknown"),
        "matches": matches,
        "matches_then": receipt["format"] == then["format"] if receipt else None,
        "matches_now": receipt["format"] == now["format"] if receipt else None,
    }


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def replay(case="receipt"):
    data, scenario, fixture = load(DEFAULT_DATA), load(SCENARIO), load(FIXTURE)
    order = next(o for o in scenario["orders"] if o["id"] == "N-131")
    edit = fixture["correction"]
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "orders.sqlite"
        ingest(path, [*data["events"], scenario["change"], edit])
        with closing(sqlite3.connect(path)) as db:
            then = resolve(db, order, order["date"])
            now = resolve(db, order, edit["recorded_at"])
            naive = resolve(db, order, edit["recorded_at"], replace=False)

    journal = fixture["journal"]
    if case in ("missing", "alternate"):
        journal = [r for r in journal if r["id"] != "D42"]
        if case == "alternate":
            journal.append(fixture["alternative"])
    elif case != "receipt":
        raise ValueError(case)
    return {
        "case": case, "order": order, "then": then, "now": now, "naive": naive,
        "journal": journal, "dispatch": reconcile(order, journal, then, now),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASES, default="receipt")
    parser.add_argument("--lang", choices=("en", "ru"), default="en")
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--json", action="store_true")
    output.add_argument("--bundle", action="store_true")
    args = parser.parse_args()
    if args.bundle:
        print(json.dumps([replay(case) for case in CASES], ensure_ascii=False))
        return
    row = replay(args.case)
    if args.json:
        print(json.dumps(row, ensure_ascii=False, indent=2))
        return
    ru = args.lang == "ru"
    print("N-131 ·", row["order"]["date"])
    for key, label in [
        ("then", "На день заказа" if ru else "On the order date"),
        ("naive", "Просто добавили" if ru else "Append only"),
        ("now", "Учли исправление" if ru else "With correction"),
    ]:
        r = row[key]
        print(f'{label} ({r["as_of"]}): {r["format"]} [{r["source"]}]')
    result = row["dispatch"]
    print("Журнал" if ru else "Log", result["status"])
    for r in result["matches"]:
        print(r["id"], r["sent_at"], r["file"], r["format"])
    if result["status"] == "sent":
        labels = ("нет", "да") if ru else ("no", "yes")
        print("Совпадение тогда / сейчас" if ru else "Matches then / now",
              labels[result["matches_then"]], "/", labels[result["matches_now"]])


if __name__ == "__main__":
    main()
