"""Записать четыре независимых ответа модели на каждое задание из cases.json."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parent
DEFAULT_MODEL = "gpt-6-luna"
ATTEMPTS = 4


def ask_model(model, prompt):
    # Отдельная сессия на обращение. В рабочей папке нет примеров или эталонов.
    with tempfile.TemporaryDirectory() as workdir:
        result = subprocess.run(
            [
                "codex", "-a", "never", "exec", "--ephemeral", "--ignore-user-config",
                "--skip-git-repo-check", "--sandbox", "read-only",
                "-c", "project_doc_max_bytes=0", "-c", 'web_search="disabled"',
                "-c", 'model_reasoning_effort="low"', "--model", model, "--json", "-",
            ],
            input=prompt, cwd=workdir, capture_output=True, encoding="utf-8", timeout=180,
        )
    if result.returncode:
        raise ValueError(f"{model}: Codex завершился с кодом {result.returncode}.")
    messages = []
    completed = False
    for line in result.stdout.splitlines():
        event = json.loads(line)
        if event["type"].startswith("item."):
            item = event["item"]
            if item["type"] not in {"agent_message", "reasoning"}:
                raise ValueError(f"{model}: в ответе зафиксирован инструмент {item['type']}.")
            if event["type"] == "item.completed" and item["type"] == "agent_message":
                messages.append(item["text"])
        elif event["type"] == "turn.completed":
            completed = True
    if not completed or not messages:
        raise ValueError(f"{model}: нет завершённого ответа.")
    return messages[-1]


def build_prompt(template, case):
    fields = ("id", "text", "sku", "initial_qty", "initial_date")
    task = {field: case[field] for field in fields}
    return template + "\n" + json.dumps(task, ensure_ascii=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--jobs", type=int, choices=range(1, 5), default=1)
    parser.add_argument("--output", type=Path, metavar="FILE", help="save JSON to a new UTF-8 file")
    args = parser.parse_args()
    if args.output is not None and (args.output.exists() or args.output.is_symlink()):
        parser.error(f"File already exists: {args.output}")
    try:
        cases = json.loads((ROOT / "cases.json").read_text(encoding="utf-8"))["cases"]
        template = (ROOT / "prompt.txt").read_text(encoding="utf-8")
        prompts = {case["id"]: build_prompt(template, case) for case in cases}
        if not prompts or len(prompts) != len(cases):
            raise ValueError("Нужны задания с различными идентификаторами.")
        jobs = [(case_id, number) for case_id in prompts for number in range(1, ATTEMPTS + 1)]

        def collect(job):
            case_id, number = job
            print(f"{args.model} · {case_id} · {number}/{ATTEMPTS}", file=sys.stderr, flush=True)
            return case_id, ask_model(args.model, prompts[case_id])

        records = {case_id: [] for case_id in prompts}
        # map сохраняет исходный порядок попыток при параллельной работе.
        with ThreadPoolExecutor(max_workers=args.jobs) as executor:
            for case_id, raw in executor.map(collect, jobs):
                records[case_id].append(raw)
    except (OSError, KeyError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"Запись прервана: {error}\n")
    text = json.dumps(records, ensure_ascii=False, indent=2)
    if args.output is None:
        print(text)
    else:
        try:
            with args.output.open("x", encoding="utf-8") as output:
                output.write(text + "\n")
        except (OSError, UnicodeError) as exc:
            parser.error(str(exc))


if __name__ == "__main__":
    main()
