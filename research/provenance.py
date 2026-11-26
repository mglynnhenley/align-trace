"""Record which model, prompts, and code produced a generated draft."""

import contextvars
import hashlib
import json
import os
import subprocess
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path

_trace = contextvars.ContextVar("aligntrace_research_trace", default=None)


def digest(value):
    if not isinstance(value, str):
        value = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(value.encode()).hexdigest()


def purpose(body):
    """Name a request by its output schema or tool, for traces and recordings."""
    name = ((body.get("text") or {}).get("format") or {}).get("name")
    if name:
        return name
    if any(str(tool.get("type", "")).startswith("openrouter:web_search") for tool in body.get("tools") or []):
        return "workflow_search"
    return "request"


@lru_cache(maxsize=1)
def code_version():
    """The deployed commit, from ALIGNTRACE_CODE_VERSION or Git, marked +dirty with local edits."""
    if configured := os.environ.get("ALIGNTRACE_CODE_VERSION", "").strip():
        return configured
    root = Path(__file__).resolve().parent.parent
    try:
        commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True,
                                text=True, timeout=5, check=True).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=root,
                               capture_output=True, text=True, timeout=5, check=True).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    return commit + ("+dirty" if dirty else "")


class Trace:
    def __init__(self):
        self.calls = []

    def meta(self):
        return {"code_version": code_version(), "calls": list(self.calls)}


@contextmanager
def trace():
    """Collect a record of each model request made in this context."""
    current = Trace()
    token = _trace.set(current)
    try:
        yield current
    finally:
        _trace.reset(token)


def record(body, response=None, error=None):
    current = _trace.get()
    if current is None:
        return
    call = {"purpose": purpose(body), "model": body.get("model", ""),
            "prompt_sha256": digest(body.get("instructions", "")), "request_sha256": digest(body)}
    for option in ("reasoning", "max_output_tokens"):
        if option in body:
            call[option] = body[option]
    if error is not None:
        call["error"] = str(error)
    else:
        call["response_sha256"] = digest(response)
    current.calls.append(call)
