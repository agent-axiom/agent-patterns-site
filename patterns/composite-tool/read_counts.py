"""Trace M1 offline. The two runs below are independent."""

from experiment import ROOT, Tools, call_composite, load_json
from live import collect_run


def show(label, trace):
    print(f"{label}: {len(trace)} [{', '.join(step['name'] for step in trace)}]")


def main():
    data = load_json(ROOT / "data.json")
    case = next(row for row in data["cases"] if row["id"] == "M1")
    saved = iter(load_json(ROOT / "decisions.json")["M1"])
    tools = Tools(data)
    _, check = collect_run(case["question"], tools, lambda messages: next(saved))
    print("M1 / live.py (recorded actions, no model)")
    show("agent", tools.trace)
    show("replay_agent", check["trace"])

    scope = check["result"]
    composite = call_composite(data, scope["period"], scope["group_by"])
    print("M1 / get_return_rate (separate run)")
    print("external_calls:", composite["external_calls"])
    show("source_reads", composite["trace"][0]["reads"])


if __name__ == "__main__":
    main()
