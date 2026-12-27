"""Записать новые ответы Codex CLI на запросы отчётов из выбранного набора."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parent
MODELS = {"compact": "gpt-6-luna", "large": "gpt-6.2-astra"}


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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=("dev", "test"), required=True)
    parser.add_argument("--compact-model", default=MODELS["compact"])
    parser.add_argument("--large-model", default=MODELS["large"])
    parser.add_argument("--jobs", type=int, choices=range(1, 5), default=1)
    parser.add_argument("--output", type=Path, metavar="FILE", help="save JSON to a new UTF-8 file")
    args = parser.parse_args()
    if args.output is not None and (args.output.exists() or args.output.is_symlink()):
        parser.error(f"File already exists: {args.output}")
    models = {"compact": args.compact_model, "large": args.large_model}
    try:
        cases = json.loads((ROOT / f"{args.split}.json").read_text(encoding="utf-8"))["cases"]
        template = (ROOT / "prompt.txt").read_text(encoding="utf-8")
        identifiers = [case["id"] for case in cases]
        if not identifiers or len(set(identifiers)) != len(identifiers):
            raise ValueError("Ожидается непустой набор запросов с уникальными идентификаторами.")
        calls = [
            (role, model, case["id"], template + "\n" + case["text"])
            for case in cases for role, model in models.items()
        ]

        def collect(call):
            role, model, identifier, prompt = call
            print(f"{model} · {identifier}", file=sys.stderr, flush=True)
            return role, identifier, ask_model(model, prompt)

        records = {role: {} for role in models}
        with ThreadPoolExecutor(max_workers=args.jobs) as executor:
            for role, case_id, raw in executor.map(collect, calls):
                records[role][case_id] = raw
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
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
