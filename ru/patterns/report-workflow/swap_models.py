"""Two opt-in model adapters for the chapter 18 lab. Only the standard library.

Both send a UTF-8 JSON object with model, temperature (0) and messages.
A trusted command reads one line on stdin and prints one raw JSON answer on
stdout. Run "python3 swap_models.py" as that command to test a scripted
response with no model. The process timeout is in seconds.
A local HTTP server accepts POST /v1/chat/completions and returns a single
choices[0].message.content string. Its timeout applies to socket operations.
Only the caller validates the proposed plan or action. Neither adapter executes it.
"""

from contextlib import closing
from http.client import HTTPConnection, HTTPException
import json
import math
import os
import re
import shlex
import subprocess
import sys

LIMIT = 65536
LOCAL = re.compile(r"http://(127\.0\.0\.1|\[::1\])(?::([1-9][0-9]{0,4}))?/v1/chat/completions")


class ModelError(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


def _stdio(command, body, timeout):
    argv = shlex.split(command) if isinstance(command, str) else list(command)
    if not argv:
        raise ModelError("transport")
    # Use only a command the reader trusts. This process is not a sandbox.
    env = {k: os.environ[k] for k in ("PATH", "SYSTEMROOT", "PATHEXT") if k in os.environ}
    result = subprocess.run(argv, input=body + b"\n", stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, env=env, timeout=timeout, check=True)
    if len(result.stdout) > LIMIT:
        raise ModelError("format")
    answer = result.stdout.decode("utf-8").strip()
    if "\n" in answer or "\r" in answer:
        raise ModelError("format")
    return answer, None


def _unique(pairs):
    if len(pairs) != len(dict(pairs)):
        raise ModelError("format")
    return dict(pairs)


def _http(url, body, timeout):
    match = LOCAL.fullmatch(url)
    if not match or int(match[2] or 80) > 65535:
        raise ModelError("transport")
    # A direct connection uses neither environment proxies nor redirects.
    host, port = match[1].strip("[]"), int(match[2] or 80)
    with closing(HTTPConnection(host, port, timeout=timeout)) as client:
        client.request("POST", "/v1/chat/completions", body, {"Content-Type": "application/json"})
        with client.getresponse() as response:
            if response.status != 200:
                raise ModelError("transport")
            data = response.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise ModelError("format")
    packet = json.loads(data.decode("utf-8"), object_pairs_hook=_unique)
    if not isinstance(packet, dict) or not isinstance(packet.get("choices"), list):
        raise ModelError("format")
    reported = packet.get("model")
    if reported is not None and (not isinstance(reported, str) or not reported.strip()):
        raise ModelError("format")
    choice, = packet["choices"]
    return choice["message"]["content"], reported


def ask(messages, *, model, timeout, command=None, url=None):
    """Return (raw answer, reported model or None). No transport is selected by default."""
    if (command is None) == (url is None) or not isinstance(model, str) or not model.strip():
        raise ModelError("transport")
    if type(timeout) not in (int, float) or not math.isfinite(timeout) or timeout <= 0:
        raise ModelError("transport")
    try:
        body = json.dumps(dict(model=model, temperature=0, messages=messages),
                          allow_nan=False).encode("utf-8")
        if command is not None:
            answer, reported = _stdio(command, body, timeout)
        else:
            answer, reported = _http(url, body, timeout)
        if not isinstance(answer, str) or not answer.strip():
            raise ModelError("format")
        return answer, reported
    except (subprocess.TimeoutExpired, TimeoutError):
        raise ModelError("timeout") from None
    except (OSError, subprocess.SubprocessError, HTTPException, OverflowError):
        raise ModelError("transport") from None
    except (ValueError, TypeError, KeyError, RecursionError):
        raise ModelError("format") from None


def demo(request):
    """A scripted fixture to test the wire protocol without an inference service."""
    task = json.loads(request["messages"][-1]["content"])
    if task["mode"] == "fixed":
        return {"plan": ["market", "archive"]}
    history = task["history"]
    if not history:
        return {"next": "market"}
    return {"next": history[-1].get("hint") or "archive"}


if __name__ == "__main__":
    print(json.dumps(demo(json.loads(sys.stdin.buffer.readline()))))
