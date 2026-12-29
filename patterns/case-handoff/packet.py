"""H3 at acceptance: share the conversation or project an explicit set of fields."""

import argparse
from itertools import combinations
import json

from experiment import DEFAULT_DATA, Ticket, check_line

FIELDS = ("line", "address", "phone")
# Only the two synthetic markers below are measured, not arbitrary personal data.
CONTACT = {"address": "8 Example Lane", "phone": "+7 000 000-00-73"}


def prepare(data, lang):
    ticket = Ticket(data, mode="handoff")
    ticket.request()
    ticket.amend()
    # Capture the current revision before constructing either specialist input.
    current = ticket.journal[-1]
    header = {"ticket": data["ticket"], "invoice": data["invoice"],
              "rev": current["rev"], "source": current["source"]}
    if lang == "ru":
        first, last = data["initial"]["text"], data["correction"]["text"]
        address, phone = "Адрес", "Телефон"
    else:
        first = f'Invoice {data["invoice"]} lists delivery twice. Please check the second charge.'
        last = "Delivery is correct. I dispute the second carry upstairs. The team only carried the goods up once."
        address, phone = "Address", "Phone"
    history = [
        {**ticket.journal[0], "text": f'{first} {address}: {CONTACT["address"]}.'},
        {**current, "text": f'{last} {phone}: {CONTACT["phone"]}.'},
    ]
    return header, history


def project(header, history, fields):
    # Explicit projection: no original message or arbitrary metadata follows the line.
    row = history[-1]
    if (row["rev"], row["source"]) != (header["rev"], header["source"]):
        raise ValueError("Refresh the log before projecting a disputed line")
    packet = {key: header[key] for key in ("ticket", "invoice", "rev", "source")}
    if "line" in fields:
        packet["line"] = row["line"]
    for key, value in CONTACT.items():
        if key in fields:  # Optional fields for the reader's experiment.
            packet[key] = value
    return packet


def inspect(packet, invoices):
    # The specialist has the packet and a separate invoice lookup, no support log.
    row = packet["history"][-1] if "history" in packet else packet
    if (row["rev"], row["source"]) != (packet["rev"], packet["source"]):
        return "stale", None
    if "line" not in row:
        return "ask_support", None
    view = {key: row[key] for key in ("rev", "source", "line")}
    return "ready", check_line(invoices[packet["invoice"]], view)


def evaluate(packet, invoices, *, messages=(), tool_results=()):
    # The calculation uses just the packet. Measure everything the recipient sees.
    incoming = {"packet": packet}
    if messages:
        incoming["messages"] = messages
    if tool_results:
        incoming["tool_results"] = tool_results
    wire = json.dumps(incoming, ensure_ascii=False, separators=(",", ":"))
    received = json.loads(wire)
    status, finding = inspect(received["packet"], invoices)
    return {**received, "status": status, "finding": finding,
            "exposed": [k for k, value in CONTACT.items() if value in wire]}


def compare(data, fields, lang):
    header, history = prepare(data, lang)
    invoices = {data["invoice"]: data["lines"]}
    full = {**header, "history": history}
    selected = project(header, history, fields)
    return {"fields": list(fields), "full": evaluate(full, invoices),
            "selected": evaluate(selected, invoices)}


def compare_inputs(data, lang):
    header, history = prepare(data, lang)
    invoices = {data["invoice"]: data["lines"]}
    selected = project(header, history, ["line"])
    lookup = {"tool": "delivery", "result": {"address": CONTACT["address"]}}
    return {
        "isolated": evaluate(selected, invoices),
        "last": evaluate(selected, invoices, messages=history[-1:]),
        "all": evaluate(selected, invoices, messages=history),
        "tool": evaluate(selected, invoices, tool_results=[lookup]),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--fields", nargs="*", choices=FIELDS, default=["line"])
    mode.add_argument("--inputs", action="store_true", help="Compare inherited inputs for the same packet")
    parser.add_argument("--lang", choices=("en", "ru"), default="en")
    parser.add_argument("--json", action="store_true")
    mode.add_argument("--bundle", action="store_true", help="All browser scenarios")
    args = parser.parse_args()
    data = json.loads(DEFAULT_DATA.read_text(encoding="utf-8"))
    if args.bundle:
        choices = [s for n in range(len(FIELDS) + 1) for s in combinations(FIELDS, n)]
        print(json.dumps({lang: [compare(data, s, lang) for s in choices]
                          for lang in ("ru", "en")}, ensure_ascii=False))
        return
    result = compare_inputs(data, args.lang) if args.inputs else compare(data, args.fields, args.lang)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return
    ru = args.lang == "ru"
    modes = result.keys() if args.inputs else ("full", "selected")
    for name in modes:
        run = result[name]
        visible = run["packet"]
        if args.inputs:
            visible = {k: run[k] for k in ("packet", "messages", "tool_results") if k in run}
        print(name, json.dumps(visible, ensure_ascii=False))
        print("  Контактные данные:" if ru else "  Contact fields:",
              len(run["exposed"]), ", ".join(run["exposed"]))
        f = run["finding"]
        if f:
            print(f'  {f["source"]} · {f["record"]} · {f["adjustment"]} ₽')
        elif run["status"] == "ask_support":
            print("  Запросить строку у поддержки" if ru else "  Ask support for the disputed line")
        else:
            print("  Сверить версию" if ru else "  Check the revision")


if __name__ == "__main__":
    main()
