"""Record a new paired run with Codex CLI. The replay needs no CLI or network."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
MODEL = "gpt-6.2-sol"
CAP = 640
MODES = {
    "full": (
        'Верни {"text":"полная сводка","source_ids":["ID"]}. '
        "Весь текст доступен для правки. Сохрани точный шаблон четырёх числовых полей."
    ),
    "scoped": (
        'Верни {"explanation":"новое заключительное объяснение","source_ids":["ID"]}. '
        "Четыре числовых поля оставит программа. Твой ответ содержит только объяснение и ссылки."
    ),
}


def unchanged_case(case, mode):
    return case


def request_text(common, case, mode):
    inputs = {"draft": case["draft"], "sources": case["sources"]}
    return f"{common.rstrip()}\n{MODES[mode]}\n\n{json.dumps(inputs, ensure_ascii=False)}\n"


def record_call(case, mode, common):
    prompt = request_text(common, case, mode)
    result = {"id": case["id"], "mode": mode, "prompt_sha256": sha256(prompt.encode()).hexdigest()}
    try:
        # The working directory is empty. The prompt contains only the draft and sources.
        with tempfile.TemporaryDirectory() as workdir:
            call = subprocess.run(
                ["codex", "-a", "never", "exec", "--ephemeral", "--ignore-user-config",
                 "--skip-git-repo-check", "--sandbox", "read-only",
                 "-c", "project_doc_max_bytes=0", "-c", 'web_search="disabled"',
                 "-c", 'model_reasoning_effort="low"', "--model", MODEL, "--json", "-"],
                input=prompt, cwd=workdir, capture_output=True, encoding="utf-8", timeout=150,
            )
    except subprocess.TimeoutExpired:
        return {**result, "status": "failed", "error": "timeout"}
    if call.returncode:
        return {**result, "status": "failed", "error": f"exit_{call.returncode}"}

    messages, turns, tool_events = [], [], []
    for line in call.stdout.splitlines():
        event = json.loads(line)
        if event["type"] == "item.completed":
            item = event["item"]
            if item["type"] == "agent_message":
                messages.append(item["text"])
            elif item["type"] != "reasoning":
                tool_events.append(item["type"])
        if event["type"] == "turn.completed":
            turns.append(event["usage"])
    if len(turns) != 1 or len(messages) != 1 or tool_events:
        return {**result, "status": "failed", "error": "unexpected_turn_message_or_tool"}
    return {**result, "status": "completed", "raw": messages[0], "usage": turns[0]}


def capture_run(series, jobs, prepare=unchanged_case):
    inputs = (ROOT / f"{series}_cases.json").read_bytes()
    reference = (ROOT / f"{series}_reference.json").read_bytes()
    common = (ROOT / f"{series}_prompt.txt").read_text(encoding="utf-8")
    cases = json.loads(inputs)["cases"]
    schedule = [
        (case, mode)
        for i, case in enumerate(cases)
        for mode in (tuple(MODES) if i % 2 == 0 else tuple(reversed(MODES)))
    ]
    client = subprocess.check_output(["codex", "--version"], encoding="utf-8").strip()

    def collect(item):
        case, mode = item
        row = record_call(prepare(case, mode), mode, common)
        print(f"{case['id']} {mode} {row['status']}", file=sys.stderr, flush=True)
        return row

    with ThreadPoolExecutor(max_workers=jobs) as pool:
        records = list(pool.map(collect, schedule))
    return {
        "recorded_at_utc": datetime.now(timezone.utc).isoformat(),
        "client": client, "model": MODEL, "reasoning_effort": "low",
        "max_answer_chars": CAP, "calls_per_draft_per_mode": 1,
        "cases_sha256": sha256(inputs).hexdigest(),
        "reference_sha256": sha256(reference).hexdigest(),
        "records": records,
    }


def write_json(parser, path, value):
    text = json.dumps(value, ensure_ascii=False, indent=2)
    if path is None:
        try:
            print(text)
        except UnicodeEncodeError:
            print(json.dumps(value, ensure_ascii=True, indent=2))
        return
    try:
        with path.open("x", encoding="utf-8") as output:
            output.write(text + "\n")
    except (OSError, UnicodeError) as exc:
        parser.error(str(exc))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jobs", type=int, choices=range(1, 5), default=2)
    parser.add_argument("--output", type=Path, metavar="FILE", help="save JSON to a new UTF-8 file")
    args = parser.parse_args()
    if args.output is not None and (args.output.exists() or args.output.is_symlink()):
        parser.error(f"File already exists: {args.output}")
    write_json(parser, args.output, capture_run("paired", args.jobs))


if __name__ == "__main__":
    main()
