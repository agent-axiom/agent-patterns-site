#!/usr/bin/env python3
"""Run independent one-call questions or evaluate saved raw JSON answers."""

import argparse
import http.client
import json
import re
import sys
from pathlib import Path

OLLAMA_HOST = "127.0.0.1"
OLLAMA_PORT = 11434
ANSWER_FIELDS = {"status", "value", "evidence"}


class TransportError(Exception):
    pass


class ServiceError(Exception):
    pass


def unique_object(pairs: list[tuple]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Повторяющееся поле JSON: {key}")
        result[key] = value
    return result


def reject_constant(value: str) -> None:
    raise ValueError(f"Недопустимая константа JSON: {value}")


def parse_json(raw: str):
    return json.loads(
        raw, object_pairs_hook=unique_object, parse_constant=reject_constant
    )


def read_object(path: Path) -> dict:
    value = parse_json(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"{path.name}: ожидается объект JSON")
    return value


def format_errors(answer) -> list[str]:
    if not isinstance(answer, dict) or set(answer) != ANSWER_FIELDS:
        return ["Формат: нужны ровно три поля status, value, evidence"]
    errors = []
    status, value, evidence = (answer[key] for key in ("status", "value", "evidence"))
    if status not in ("known", "insufficient"):
        errors.append("status: допустимы только known и insufficient")
    if not isinstance(evidence, list) or any(
        not isinstance(item, str) or re.fullmatch(r"[1-9][0-9]*", item) is None
        for item in evidence
    ):
        errors.append(
            "evidence: нужен список строковых номеров абзацев, например ['1']"
        )
    elif len(evidence) != len(set(evidence)):
        errors.append("evidence: повторяющиеся номера абзацев запрещены")
    if status == "known":
        if not isinstance(value, str) or not value.strip():
            errors.append("known требует непустую строку value")
        if evidence == []:
            errors.append("known требует хотя бы один подтверждающий абзац")
    if status == "insufficient" and (value is not None or evidence != []):
        errors.append("insufficient требует value=null и evidence=[]")
    return errors


def evaluate(raw: str, expected: dict) -> dict:
    try:
        answer = parse_json(raw)
    except ValueError as exc:
        return {"outcome": "fail", "reasons": [f"Не JSON: {exc}"], "response": None}
    reasons = format_errors(answer)
    if not reasons:
        if answer["status"] != expected["status"]:
            reasons.append(
                f"status: ожидалось {expected['status']}, получено {answer['status']}"
            )
        if answer["value"] != expected["value"]:
            reasons.append(
                "value не совпадает с каноническим значением: "
                f"ожидалось {json.dumps(expected['value'], ensure_ascii=False)}"
            )
        missing = sorted(set(expected["evidence"]) - set(answer["evidence"]))
        extra = sorted(set(answer["evidence"]) - set(expected["evidence"]))
        if missing:
            reasons.append(f"evidence: отсутствуют обязательные абзацы {missing}")
        if extra:
            reasons.append(f"evidence: лишние или неподтверждающие абзацы {extra}")
    return {
        "outcome": "fail" if reasons else "pass",
        "reasons": reasons,
        "response": answer,
    }


def ask_ollama(model: str, prompt: str) -> str:
    payload = json.dumps(
        {"model": model, "prompt": prompt, "stream": False, "format": "json"}
    ).encode("utf-8")
    connection = http.client.HTTPConnection(OLLAMA_HOST, OLLAMA_PORT, timeout=120)
    try:
        connection.request(
            "POST",
            "/api/generate",
            body=payload,
            headers={"Content-Type": "application/json"},
        )
        response = connection.getresponse()
        body = response.read()
        status, reason = response.status, response.reason
    except (OSError, http.client.HTTPException) as exc:
        raise TransportError(str(exc)) from exc
    finally:
        connection.close()
    if status != 200:
        raise ServiceError(f"Ollama HTTP {status}: {reason}")
    try:
        envelope = parse_json(body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise ServiceError(f"Некорректная оболочка ответа Ollama: {exc}") from exc
    if not isinstance(envelope, dict) or not isinstance(envelope.get("response"), str):
        raise ServiceError("Ollama API не вернул строковое поле response")
    if envelope.get("error") or envelope.get("done") is not True:
        raise ServiceError("Ollama API сообщил об ошибке или незавершённом ответе")
    return envelope["response"]


def check_ids(values: dict, questions: dict, name: str) -> None:
    if set(values) != set(questions):
        raise ValueError(
            f"{name}: идентификаторы должны точно совпадать с questions.json"
        )


def make_report(questions: dict, expected: dict, prompts: dict, saved, model) -> dict:
    rows = []
    for question_id, question in questions.items():
        row = {"id": question_id, "question": question, "raw_response": None}
        try:
            raw = (
                ask_ollama(model, prompts[question_id]) if model else saved[question_id]
            )
            row.update(raw_response=raw, **evaluate(raw, expected[question_id]))
        except (TransportError, ServiceError) as exc:
            outcome = (
                "transport_error"
                if isinstance(exc, TransportError)
                else "service_error"
            )
            row.update(outcome=outcome, reasons=[str(exc)], response=None)
        rows.append(row)
    totals = {
        name: sum(row["outcome"] == name for row in rows)
        for name in ("pass", "fail", "transport_error", "service_error")
    }
    return {"total": len(rows), "counts": totals, "results": rows}


def print_report(report: dict) -> None:
    print(f"Режим: {report['mode']}")
    if report["model"]:
        print(f"Модель: {report['model']}")
    for row in report["results"]:
        print(f"\n{row['id']}: {row['question']} — {row['outcome']}")
        if row["raw_response"] is not None:
            print(f"  Ответ: {row['raw_response']}")
        for reason in row["reasons"]:
            print(f"  {reason}")
    counts = report["counts"]
    print(
        f"\nПройдено {counts['pass']}/{report['total']}; "
        f"неверных ответов {counts['fail']}; "
        f"сбоев транспорта {counts['transport_error']}; "
        f"ошибок оболочки API {counts['service_error']}"
    )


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


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--prompt", metavar="ID", help="показать точный промпт вопроса")
    mode.add_argument("--model", metavar="NAME", help="вызвать локальную модель Ollama")
    mode.add_argument(
        "--responses", type=Path, help="проверить отдельный файл сырых ответов"
    )
    parser.add_argument("--json", action="store_true", help="вывести отчёт JSON")
    parser.add_argument("--output", type=Path, metavar="FILE", help="save JSON to a new UTF-8 file")
    args = parser.parse_args()
    if args.output is not None and (args.output.exists() or args.output.is_symlink()):
        parser.error(f"File already exists: {args.output}")
    if args.prompt is not None and (args.json or args.output is not None):
        parser.error("--prompt печатает сам промпт и несовместим с --json и --output")
    if args.model is not None and not args.model.strip():
        parser.error("имя модели не должно быть пустым")
    root = Path(__file__).resolve().parent
    try:
        template = (root / "prompt.txt").read_text(encoding="utf-8").rstrip("\r\n")
        document = (root / "document.txt").read_text(encoding="utf-8").rstrip("\r\n")
        questions = read_object(root / "questions.json")
        if not document.strip() or not all(
            item in template for item in ("{document}", "{question}")
        ):
            raise ValueError("Нужны непустой документ и обе подстановки в prompt.txt")
        if not questions or any(
            not key.strip() or not isinstance(value, str) or not value.strip()
            for key, value in questions.items()
        ):
            raise ValueError(
                "questions.json: нужен непустой объект id → непустой вопрос"
            )
        prompts = {
            key: template.replace("{document}", document).replace(
                "{question}", question
            )
            for key, question in questions.items()
        }
        if args.prompt is not None:
            if args.prompt not in questions:
                raise ValueError(f"Неизвестный вопрос: {args.prompt}")
            sys.stdout.write(prompts[args.prompt])
            return 0
        expected = read_object(root / "expected.json")
        check_ids(expected, questions, "expected.json")
        for key, value in expected.items():
            if not isinstance(value, dict) or set(value) != ANSWER_FIELDS | {"why"}:
                raise ValueError(
                    f"expected.json/{key}: нужны status, value, evidence, why"
                )
            errors = format_errors({name: value[name] for name in ANSWER_FIELDS})
            if errors or not isinstance(value["why"], str) or not value["why"].strip():
                raise ValueError(f"expected.json/{key}: неверный эталон {errors}")
        saved = None
        if args.model is None:
            path = (
                args.responses if args.responses is not None else root / "recorded.json"
            )
            saved = read_object(path)
            check_ids(saved, questions, path.name)
            if any(not isinstance(raw, str) for raw in saved.values()):
                raise ValueError(f"{path.name}: каждый сырой ответ должен быть строкой")
        report = make_report(questions, expected, prompts, saved, args.model)
    except (OSError, ValueError) as exc:
        print(f"Ошибка входных данных: {exc}", file=sys.stderr)
        return 2
    report.update(
        mode="ollama" if args.model else "responses" if args.responses else "recorded",
        model=args.model,
    )
    if args.json or args.output is not None:
        write_json(parser, args.output, report)
    else:
        print_report(report)
    if report["counts"]["transport_error"] or report["counts"]["service_error"]:
        return 3
    return int(report["counts"]["fail"] > 0)


if __name__ == "__main__":
    raise SystemExit(main())
