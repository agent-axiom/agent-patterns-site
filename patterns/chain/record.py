#!/usr/bin/env python3
"""Collect fresh answers with a model command that reads one prompt from stdin."""

import argparse
import json
from pathlib import Path
import subprocess
import sys

from chain import build_prompt, read_object


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "command", nargs=argparse.REMAINDER, help="команда и аргументы модели"
    )
    command = parser.parse_args().command
    if not command:
        parser.error(
            "укажите команду для запуска модели, например ollama run MODEL_NAME"
        )
    root = Path(__file__).resolve().parent
    records = {}
    try:
        cases = read_object(root / "cases.json")
        policy = read_object(root / "policy.json")
        for case_id, request in cases.items():
            outputs = {}
            for branch in ("direct", "extract"):
                prompt = build_prompt(root, branch, request, policy)
                print(f"{case_id} / {branch}", file=sys.stderr, flush=True)
                response = subprocess.run(
                    command,
                    input=prompt,
                    stdout=subprocess.PIPE,
                    encoding="utf-8",
                    check=True,
                    timeout=300,
                )
                outputs[branch] = response.stdout
            records[case_id] = outputs
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f"Не удалось собрать запись: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(records, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
