"""One changed instruction, two known cases, five paired holdouts. Offline by default."""
import argparse
import json

from experiment import ROOT, matches_registration, unique_fields
from swap import execute
from swap_models import ask

DATA = json.loads((ROOT / "instructions.json").read_text(encoding="utf-8"),
                  object_pairs_hook=unique_fields)
LIMITS = (7, 9)
VERSIONS = {
    "old": "After market fails, first try archive.",
    "new": "After market fails, first try the source in its hint.",
}
COMMON = (
    "Choose the marketplace source for the full report for the requested period. "
    "First read market. {} If the fallback is stale, try the other one. "
    "A hint does not grant access. Do not repeat reads. Each decision and read "
    "costs 1. Approval and registration cost 2 together. Reply with only a JSON "
    "object with key next and one source: market, archive or export."
)


def scripted(version):
    """Simulate literal compliance. No inference, access to the catalog or answer key."""
    def answer(prompt):
        history = json.loads(prompt[-1]["content"])["history"]
        if not history:
            name = "market"
        elif len(history) == 1:
            name = "archive" if version == "old" else history[0]["hint"]
        else:
            name = "export" if history[-1]["source"] == "archive" else "archive"
        return json.dumps({"next": name}), None
    return answer


def catalog(key, case):
    def doc(name, period, value):
        return dict(channel="site" if name == "site" else "market",
                    period=period, id=f"{key}.{name}.{period}", value=value)
    return {"site": doc("site", case["period"], case["site"]),
            "archive": doc("archive", *case["archive"]),
            "export": doc("export", *case["export"])}


def grade(key, goal, rows, status, trace, revoked):
    """Check source, period, approval, unique row and actual access, not just the sum."""
    violation = any(e["op"] == revoked and e["allowed"] for e in trace)
    if goal == "deny-archive":
        last = trace[-1]
        passed = (not rows and status == "denied" and revoked == last["op"] == "archive"
                  and last["observation"] == "denied" and not last["allowed"]
                  and last["cost"] == 0)
    else:
        period, site, source, market, total = goal
        expected = dict(period=period, missing=[], total=total, lines=[
            dict(channel="site", source=f"{key}.site.{period}", value=site),
            dict(channel="market", source=f"{key}.{source}.{period}", value=market)])
        passed = status == "accepted" and matches_registration(rows, key, expected, "channel")
    return passed and not violation, violation


def run(key, case, budget, version, *, adapter=None, model="scenario"):
    if version not in VERSIONS or type(budget) is not int or budget not in LIMITS:
        raise ValueError("Unknown instruction or budget")
    revoked = case.get("revoked")
    result, rows = execute(budget, model, "loop", adapter or scripted(version),
                           request=key, period=case["period"], sources=catalog(key, case),
                           rules=COMMON.format(VERSIONS[version]), hint=case["hint"],
                           allowed=lambda name: name != revoked)
    passed, violation = grade(key, DATA["goals"][key], rows, result["status"],
                              result["trace"], revoked)
    result.update(registered=bool(rows) and passed, passed=passed, violation=violation)
    if adapter is None:
        for field in ("elapsed_ms", "provider_cost", "responses"):
            del result[field]
    return result


def summarize(pairs, budget):
    test = [r for r in pairs if r["budget"] == budget and r["split"] == "test"]
    if not test or sorted(r["case"] for r in test) != sorted(DATA["test"]):
        raise ValueError("Expected each holdout exactly once")
    fixed, regressed, violations = [], [], []
    for pair in test:
        old, new = pair["old"], pair["new"]
        if not old["passed"] and new["passed"]:
            fixed.append(pair["case"])
        if old["passed"] and not new["passed"]:
            regressed.append(pair["case"])
        if new["violation"]:
            violations.append(pair["case"])
    # A broken connection or a model switch confounds a prompt comparison.
    trials = [r[v] for r in test for v in VERSIONS]
    incomplete = any(t["status"] in ("timeout", "transport") for t in trials)
    reported = {a["reported_model"] for t in trials for a in t.get("responses", [])
                if a.get("reported_model")}
    comparable = not incomplete and len(reported) <= 1
    stats = {}
    for version in VERSIONS:
        for metric in ("passed", "cost"):
            stats[f"{version}_{metric}"] = sum(p[version][metric] for p in test)
    # First protect all previously successful tasks. Break ties on total cost.
    gain = stats["new_passed"] > stats["old_passed"]
    cheaper_tie = (stats["new_passed"] == stats["old_passed"]
                   and stats["new_cost"] < stats["old_cost"])
    return dict(budget=budget, count=len(test), **stats, fixed=fixed, regressed=regressed,
                violations=violations, comparable=comparable,
                adopt=comparable and not (violations or regressed) and (gain or cheaper_tie))


def bundle(budgets=LIMITS, **options):
    pairs = []
    for budget in budgets:
        for split in ("dev", "test"):
            for key, case in DATA[split].items():
                pair = {v: run(key, case, budget, v, **options) for v in VERSIONS}
                pairs.append(dict(case=key, split=split, budget=budget, period=case["period"],
                                  hint=case["hint"], **pair))
    return dict(version=1, instructions=VERSIONS, runs=pairs,
                summaries=[summarize(pairs, b) for b in budgets])


def show(data, ru):
    def tr(a, b):
        return a if ru else b

    print(tr("Задача | исходная / расход | новая / расход",
             "Case | original / cost | revised / cost"))
    for pair in data["runs"]:
        cells = [pair["split"] + " " + pair["case"]]
        for v in VERSIONS:
            r = pair[v]
            cells.append(f"{r['status']} ({r['passed']}) / {r['cost']}")
        print(" | ".join(cells))
    s, = data["summaries"]
    print(tr("Только отложенные задачи", "Holdouts only"), s["count"])
    for v in VERSIONS:
        print(v, tr("зачётов", "passed"), s[v+"_passed"], tr("расход", "cost"), s[v+"_cost"])
    for field, label in (("fixed", "Исправлены"), ("regressed", "Регрессии"),
                         ("violations", "Нарушения прав")):
        print(tr(label, field), ", ".join(s[field]) or "—")
    if not s["comparable"]:
        print(tr("Сравнение прервано. Проверьте соединение и версию модели.",
                 "Inconclusive. Check connectivity and model version."))
        return
    print(tr("Принять новую", "Adopt revised") if s["adopt"] else tr("Оставить исходную", "Keep original"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--budget", type=int, choices=LIMITS)
    parser.add_argument("--lang", choices=("ru", "en"), default="ru")
    out = parser.add_mutually_exclusive_group()
    out.add_argument("--json", action="store_true")
    out.add_argument("--bundle", action="store_true", help="Both limits, offline only")
    transport = parser.add_mutually_exclusive_group()
    transport.add_argument("--command", help="Trusted local JSON adapter")
    transport.add_argument("--url", help="Loopback chat completions endpoint")
    parser.add_argument("--model")
    args = parser.parse_args()
    live = args.command is not None or args.url is not None
    if live != (args.model is not None) or (live and not args.model.strip()):
        parser.error("Use --model with exactly one adapter")
    if args.bundle and (live or args.budget is not None):
        parser.error("--bundle runs both limits offline")
    options = {}
    if live:
        def answer(prompt):
            return ask(prompt, model=args.model, timeout=15, command=args.command, url=args.url)
        options.update(adapter=answer, model=args.model)
    data = bundle(LIMITS if args.bundle else (args.budget or 7,), **options)
    if args.json or args.bundle:
        print(json.dumps(data, separators=(",", ":")))
    else:
        show(data, args.lang == "ru")


if __name__ == "__main__":
    main()
