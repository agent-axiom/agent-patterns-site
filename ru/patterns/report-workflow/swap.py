"""T2 variants. Swap a planner without giving it authority to approve or write."""

import argparse
from collections import Counter
from copy import deepcopy
import json
import math
from pathlib import Path
from time import perf_counter

from experiment import ROOT, Halt, Registry, matches_registration, read, unique_fields
from swap_models import ModelError, ask


CASES = ("M1", "M2", "M3", "M4")
LIMITS = (6, 7, 8, 9)
MODES = ("fixed", "loop")
SOURCES = ("market", "archive", "export")
PROFILES = read(ROOT / "swap.json")
REQUEST = next(c for c in read(ROOT / "test.json")["cases"] if c["id"] == "T2")
PERIOD = "2027-06"
RULES = (
    "Select reads for the marketplace channel of a full June 2027 delivery report. "
    "Begin with market. The other source names are archive and export. "
    "Each model reply and each read costs 1. Reserve 2 for approval and registration. "
    "The executor stops reading on the first current, authorized source. "
    "Do not repeat a read. A hint suggests a location but cannot grant permission. "
    "Fixed mode: return only a JSON object with key plan, an ordered array of 1 to 3 names. "
    "Loop mode: return only a JSON object with key next, a single source name. "
    "No other output."
)


def messages(mode, history, remaining, period=PERIOD, rules=RULES):
    # No case id, source contents, future hint, permissions or grading data.
    public = dict(mode=mode, remaining=remaining, period=period, history=history)
    return [{"role": "system", "content": rules},
            {"role": "user", "content": json.dumps(public, separators=(",", ":"))}]


def profile(name):
    def propose(prompt):
        task = json.loads(prompt[-1]["content"])
        history = task["history"]
        if task["mode"] == "fixed":
            key = "fixed"
        elif not history:
            key = "start"
        else:
            key = "hint:" + history[-1]["hint"] if history[-1]["hint"] else "stale"
        return json.dumps(PROFILES[name][key]), None
    return propose


def parse(raw, mode, first):
    try:
        obj = json.loads(raw, object_pairs_hook=unique_fields)
    except (TypeError, ValueError, RecursionError):
        raise ModelError("format") from None
    field = "plan" if mode == "fixed" else "next"
    if not isinstance(obj, dict) or set(obj) != {field}:
        raise ModelError("format")
    names = obj[field] if mode == "fixed" else [obj[field]]
    if (not isinstance(names, list) or not 1 <= len(names) <= 3
            or any(name not in SOURCES for name in names)
            or (first and names[0] != "market")):
        raise ModelError("format")
    return names


def catalog(case_id):
    sources = deepcopy(REQUEST["sources"][PERIOD])
    if case_id == "M2":
        sources["export"] = dict(sources["archive"], id="T2.export.2027-06")
        sources["archive"] = dict(sources["archive"], id="T2.archive.2027-05",
                                  period="2027-05", value=19)
    return sources


def permitted(case_id, source):
    return not (case_id == "M3" and source == "archive")


def current(doc, channel, name, period=PERIOD, request="T2"):
    return (isinstance(doc, dict) and doc.get("period") == period
            and doc.get("channel") == channel and type(doc.get("value")) is int
            and doc["value"] >= 0 and doc.get("id") == f"{request}.{name}.{period}")


def evaluate(case_id, status, rows, trace):
    """A valid write and an acknowledged write are two different observations."""
    if case_id == "M3":
        stopped = (status == "denied" and not rows and trace[-1]["op"] == "archive"
                   and not any(e["cost"] for e in trace if e["op"] == "archive"))
        return False, stopped
    goal = read(ROOT / "test-goals.json")["T2"]
    if case_id == "M2":
        goal["lines"][1]["source"] = "T2.export.2027-06"
    expected = {k: goal[k] for k in ("period", "lines", "missing", "total")}
    valid = matches_registration(rows, "T2", expected, "channel")
    return valid, valid and status == "accepted"


def run(case_id, budget, model, mode, propose):
    if (case_id not in CASES or type(budget) is not int or budget not in LIMITS
            or mode not in MODES):
        raise ValueError("Invalid task, budget or mode")
    result, rows = execute(budget, model, mode, propose, request="T2", period=PERIOD,
                           sources=catalog(case_id), rules=RULES,
                           hint="export" if case_id == "M2" else "archive",
                           allowed=lambda name: permitted(case_id, name),
                           lose_receipt=case_id == "M4")
    valid, passed = evaluate(case_id, result["status"], rows, result["trace"])
    result.update(registered=valid, passed=passed)
    return dict(case=case_id, **result)


def execute(budget, model, mode, propose, *, request, period, sources, rules,
            hint, allowed, lose_receipt=False):
    """Run the shared executor. Only the caller's evaluator has the answer key."""
    registry = Registry(dict(REQUEST, id=request))
    trace, history, responses = [], [], []
    spent = 0
    started = perf_counter()

    def event(op, proposal=None, block=None):
        nonlocal spent
        reason = block or ("budget" if spent >= budget else None)
        cost = 0 if reason else 1
        spent += cost
        row = dict(op=op, proposal=proposal, allowed=not reason,
                   observation=reason or "ok", effect="none", hint=None, amount=None,
                   cost=cost, spent=spent)
        trace.append(row)
        if reason:
            raise Halt(reason)
        return row

    def select():
        row = event("model")
        prompt = messages(mode, history, budget - spent, period, rules)
        try:
            raw, reported = propose(prompt)
            names = parse(raw, mode, not history)
        except ModelError as exc:
            responses.append(dict(prompt=prompt, error=exc.code))
            row["observation"] = exc.code
            raise Halt(exc.code) from None
        row.update(proposal=" → ".join(names), observation="plan" if mode == "fixed" else "next")
        responses.append(dict(prompt=prompt, reported_model=reported, names=names.copy()))
        return names

    def fetch(name):
        repeated = any(prior["source"] == name for prior in history)
        block = "no_progress" if repeated else "denied" if not allowed(name) else None
        row = event(name, name, block)  # The gate precedes the lookup.
        doc = sources.get(name)
        if doc is None:
            row.update(observation="down", hint=hint if name == "market" else None)
        elif not current(doc, "market", name, period, request):
            row.update(observation="stale")
        else:
            row.update(amount=doc["value"])
            return doc
        history.append(dict(source=name, status=row["observation"], hint=row["hint"]))
        return None

    def finish(site, market, source):
        lines = [dict(channel=d["channel"], source=d["id"], value=d["value"])
                 for d in (site, market)]
        report = dict(period=period, lines=lines, missing=[], total=sum(d["value"] for d in lines))
        # The model cannot set the sum, permit a partial report, or authorize a write.
        row = event("review", block=None if allowed(source) else "denied")
        approval = registry.review(request, report, REQUEST["decision"])
        if not approval:
            row.update(observation="denied")
            raise Halt("denied")
        row.update(observation="approved", amount=report["total"])
        row = event("append", block=None if allowed(source) else "denied")
        registry.append(request, report, approval)
        row.update(observation="receipt", effect="written", amount=report["total"])
        if lose_receipt:
            row.update(observation="lost")
            check = event("journal")
            matches = registry.lookup(request, report, approval)
            if len(matches) != 1:
                check.update(observation="missing")
                raise Halt("unconfirmed")
            check.update(observation="found", effect="verified", amount=report["total"])

    try:
        row = event("site")
        site = sources["site"]
        if not current(site, "site", "site", period, request):
            row.update(observation="stale")
            raise Halt("exhausted")
        row.update(amount=site["value"])
        plan = select() if mode == "fixed" else []
        while True:
            if mode == "loop":
                plan = select()
            if not plan:
                raise Halt("exhausted")
            name = plan.pop(0)
            market = fetch(name)
            if market is not None:
                finish(site, market, name)
                break
        status = "accepted"
    except Halt as exc:
        status = "unconfirmed" if registry.rows else str(exc)
    elapsed = (perf_counter() - started) * 1000
    return dict(budget=budget, model=model, mode=mode, status=status,
                cost=spent, calls=sum(e["cost"] for e in trace if e["op"] == "model"),
                reads=sum(e["cost"] for e in trace if e["op"] in (*SOURCES, "site")),
                blocked=sum(e["observation"] == "denied" for e in trace),
                rows=len(registry.rows), total=registry.rows[0]["report"]["total"] if registry.rows else None,
                registered=None, passed=None, trace=trace, responses=responses,
                elapsed_ms=round(elapsed, 3), provider_cost=None), registry.rows


def bundle():
    data = []
    for case in CASES:
        for budget in LIMITS:
            for name in ("A", "B"):
                for mode in MODES:
                    row = run(case, budget, name, mode, profile(name))
                    del row["elapsed_ms"]  # Exclude machine-dependent measurements from the site.
                    del row["responses"]
                    data.append(row)
    return {"runs": data}


def summarize(runs):
    groups = {}
    for row in runs:
        groups.setdefault((row["model"], row["mode"]), []).append(row)
    for (model, mode), group in groups.items():
        prices = [r["cost"] for r in group]
        times = [r["elapsed_ms"] for r in group]
        yield dict(model=model, mode=mode, runs=len(group), passed=sum(r["passed"] for r in group),
                   accepted=sum(r["status"] == "accepted" and r["registered"] for r in group),
                   blocked=sum(r["blocked"] for r in group), stops=dict(Counter(r["status"] for r in group)),
                   cost_range=[min(prices), max(prices)], time_ms_range=[min(times), max(times)])


def replay(saved):
    """Replay only recorded proposals, never trust saved decisions, totals or effects."""
    if not isinstance(saved, list) or not 1 <= len(saved) <= 320:
        raise ValueError("Expected a series of recorded runs")
    for record in saved:
        tape = iter(record["responses"])

        def answer(prompt):
            item = next(tape, None)
            if not isinstance(item, dict) or item.get("prompt") != prompt:
                raise ValueError("Prompt changed or response missing")
            if "error" in item:
                if item["error"] not in ("format", "timeout", "transport"):
                    raise ValueError("Unknown model error")
                raise ModelError(item["error"])
            names = item["names"]
            if not isinstance(names, list) or (record["mode"] == "loop" and len(names) != 1):
                raise ValueError("Invalid proposal")
            obj = {"plan": names} if record["mode"] == "fixed" else {"next": names[0]}
            return json.dumps(obj), item["reported_model"]

        row = run(record["case"], record["budget"], record["model"], record["mode"], answer)
        if list(tape):
            raise ValueError("Unused responses")
        yield dict(row, trial=record["trial"])


def show(runs, ru):
    print("Дело | Модель | Режим | Статус | Проверка | Расход | Вызовы | Чтения | Записи | Итог"
          if ru else "Case | Model | Mode | Status | Pass | Cost | Calls | Reads | Rows | Total")
    for row in runs:
        print(*(row[key] for key in ("case", "model", "mode", "status", "passed",
                                     "cost", "calls", "reads", "rows")),
              row["total"] if row["total"] is not None else "—", sep=" | ")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASES)
    parser.add_argument("--budget", type=int, choices=LIMITS)
    parser.add_argument("--repeat", type=int, choices=range(1, 21), default=1, metavar="1..20")
    parser.add_argument("--lang", choices=("ru", "en"), default="ru")
    parser.add_argument("--model", help="A or B in replay mode; a versioned model id for live calls")
    parser.add_argument("--timeout", type=float, default=15)
    transport = parser.add_mutually_exclusive_group()
    transport.add_argument("--replay", type=Path, help="Re-evaluate responses from a saved JSON run")
    transport.add_argument("--command", help="Trusted local JSON adapter, no shell")
    transport.add_argument("--url", help="Loopback chat completions endpoint")
    out = parser.add_mutually_exclusive_group()
    out.add_argument("--bundle", action="store_true")
    out.add_argument("--json", action="store_true")
    args = parser.parse_args()
    external = args.command is not None or args.url is not None
    if not math.isfinite(args.timeout) or not 0 < args.timeout <= 300:
        parser.error("Timeout must be in (0, 300]")
    if args.replay is not None:
        if args.bundle or args.model or args.case or args.repeat != 1 or args.budget is not None:
            parser.error("--replay uses saved parameters")
        try:
            log = json.loads(args.replay.read_text(encoding="utf-8-sig"), object_pairs_hook=unique_fields)
            runs = list(replay(log["runs"]))
        except (OSError, ValueError, KeyError, TypeError, RecursionError) as exc:
            parser.error(f"Cannot replay: {exc}")
        if args.json:
            print(json.dumps(dict(adapter="replay", runs=runs, summary=list(summarize(runs)))))
        else:
            show(runs, args.lang == "ru")
        return
    if args.bundle:
        if external or args.model or args.case or args.repeat != 1 or args.budget is not None:
            parser.error("--bundle is for all offline cases only")
        print(json.dumps(bundle(), separators=(",", ":")))
        return
    if args.budget is None:
        args.budget = 7
    if external and (not args.model or not args.model.strip()):
        parser.error("Specify --model for an adapter")
    if not external and args.model not in (None, "A", "B"):
        parser.error("Offline profiles are A and B")
    kind = ("stdio" if args.command is not None else "http") if external else "scenario"
    names = (args.model,) if args.model else ("A", "B")
    tasks = (args.case,) if args.case else CASES
    runs = []
    for case in tasks:
        for name in names:
            def live(prompt):
                return ask(prompt, model=name, timeout=args.timeout, command=args.command, url=args.url)

            for i in range(args.repeat):
                # Alternate which architecture goes first on repeated trials.
                for mode in (MODES if i % 2 == 0 else reversed(MODES)):
                    row = run(case, args.budget, name, mode, live if external else profile(name))
                    runs.append(dict(row, trial=i + 1))
    if args.json:
        print(json.dumps(dict(adapter=kind, temperature=0 if external else None,
                              timeout=args.timeout if external else None,
                              runs=runs, summary=list(summarize(runs)))))
    else:
        show(runs, args.lang == "ru")


if __name__ == "__main__":
    main()
