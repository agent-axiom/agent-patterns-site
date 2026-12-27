"""Replay a confirmed change with two local caches and one SQLite store."""

import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from experiment import DEFAULT_DATA, decision, find_order, from_db, ingest

SCENARIO = Path(__file__).with_suffix(".json")


def read_order(db, cache, order, as_of):
    client = order["client"]
    loaded = client not in cache
    if loaded:
        cache[client] = from_db(db, client, as_of)
    events = cache[client]
    answer = decision(events, order, "scoped")
    return {
        "loaded": loaded,
        "visible": sorted(e["id"] for e in events),
        "format": answer["format"],
        "source": answer["source"],
    }


def replay(path, data, scenario, restart=False):
    """Use a fresh store and process requests in chronological order."""
    orders = data["orders"] + scenario["orders"]

    def requested(ref):
        if not isinstance(ref, dict):
            raise ValueError("Each reference needs a client and an order number")
        return find_order(orders, ref.get("client"), ref.get("order"))

    # Resolve the entire sequence before importing events or warming either cache.
    warmup = [requested(ref) for ref in scenario["warmup"]]
    steps = [(probe, requested(probe)) for probe in scenario["probes"]]
    change = scenario["change"]
    caches = {"stale": {}, "refresh": {}}
    previous = scenario["probes"][0]["as_of"]
    if (
        not max(e["recorded_at"] for e in data["events"])
        <= previous
        < change["recorded_at"]
    ):
        raise ValueError("Start after S1–S4 and before the change")
    ingest(path, data["events"])
    rows = []
    with closing(sqlite3.connect(path)) as db:
        for order in warmup:
            for cache in caches.values():
                read_order(db, cache, order, previous)
        for probe, order in steps:
            as_of = probe["as_of"]
            if as_of < previous:
                raise ValueError("Replay requests in chronological order")
            if previous < change["recorded_at"] <= as_of:
                ingest(path, [change])
                caches["refresh"].pop(change["client"], None)
                if restart:
                    for cache in caches.values():
                        cache.clear()
            previous = as_of
            row = {"id": probe["id"], "as_of": as_of, "order": order}
            for mode, cache in caches.items():
                answer = read_order(db, cache, order, as_of)
                expected = probe["expected"]
                answer["correct"] = (answer["format"], answer["source"]) == (
                    expected["format"],
                    expected["source"],
                )
                row[mode] = answer
            rows.append(row)
    return rows


def compare(restart=False):
    data = json.loads(DEFAULT_DATA.read_text(encoding="utf-8"))
    scenario = json.loads(SCENARIO.read_text(encoding="utf-8"))
    with TemporaryDirectory() as folder:
        return replay(Path(folder) / "orders.sqlite", data, scenario, restart)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", help="show one probe after replaying the sequence")
    parser.add_argument(
        "--restart", action="store_true", help="clear both caches after S5"
    )
    parser.add_argument("--lang", choices=["en", "ru"], default="en")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    rows = compare(args.restart)
    if args.case:
        rows = [r for r in rows if r["id"] == args.case]
        if not rows:
            parser.error("Choose P11–P17")
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return
    ru = args.lang == "ru"
    for row in rows:
        order = row["order"]
        print(f"{row['id']} · {row['as_of']} → {order['client']} / {order['id']} ({order['date']})")
        for mode in ("stale", "refresh"):
            a = row[mode]
            origin = "SQLite" if a["loaded"] else ("кэш" if ru else "cache")
            grade = "OK" if a["correct"] else ("ошибка" if ru else "wrong")
            print(
                f"  {mode:7} {origin} {','.join(a['visible'])} → {a['format']} [{a['source']}] · {grade}"
            )
    for mode in ("stale", "refresh"):
        print(mode, f"{sum(row[mode]['correct'] for row in rows)}/{len(rows)}")


if __name__ == "__main__":
    main()
