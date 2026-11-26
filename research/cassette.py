"""Record and replay model requests and article fetches.

ALIGNTRACE_LLM_MODE selects live (default), record, or replay, and
ALIGNTRACE_LLM_CASSETTE names the JSONL file. In record mode every model request
and article fetch made by the research package is appended to the file with its
response or error. In replay mode the same requests are served from the file in
recorded order and nothing reaches the network. A request missing from the file
raises ResearchError rather than falling back to a live call.

Entries are keyed by a hash of the full request, including the model, prompt,
schema, and inputs, so any change to these needs a new recording. Recording
appends, so start from an empty file. Cassettes contain the request inputs; keep
recordings of private workspace content out of Git.
"""

import base64
import json
import os
import threading
from collections import Counter, defaultdict
from contextlib import contextmanager
from http.client import HTTPException
from pathlib import Path

from .errors import ResearchError
from .provenance import digest, purpose

MODES = ("live", "record", "replay")
_lock = threading.Lock()
_loaded = {}
_override = None


class Cassette:
    def __init__(self, path, mode):
        if mode not in ("record", "replay"):
            raise ValueError(f"Unsupported cassette mode: {mode}")
        self.path = Path(path)
        self.mode = mode
        self._entries = defaultdict(list)
        self._cursor = Counter()
        if mode == "replay":
            if not self.path.is_file():
                raise ResearchError(f"No recorded responses at {self.path}.")
            for line in self.path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    entry = json.loads(line)
                    self._entries[entry["key"]].append(entry)
        else:
            self.path.parent.mkdir(parents=True, exist_ok=True)

    def replay(self, key, description):
        with _lock:
            entries = self._entries.get(key, [])
            index = self._cursor[key]
            if index >= len(entries):
                raise ResearchError(f"The recording has no response for this {description}. Record it again.")
            self._cursor[key] += 1
            return entries[index]

    def record(self, entry):
        line = json.dumps(entry, ensure_ascii=False, sort_keys=True) + "\n"
        with _lock, self.path.open("a", encoding="utf-8") as file:
            file.write(line)


def active():
    """Return the cassette in use, or None for live requests."""
    if _override is not None:
        return _override
    mode = os.environ.get("ALIGNTRACE_LLM_MODE", "live").strip() or "live"
    if mode not in MODES:
        raise ResearchError(f"ALIGNTRACE_LLM_MODE must be one of {', '.join(MODES)}.")
    if mode == "live":
        return None
    path = os.environ.get("ALIGNTRACE_LLM_CASSETTE", "").strip()
    if not path:
        raise ResearchError("Set ALIGNTRACE_LLM_CASSETTE to record or replay model requests.")
    with _lock:
        if (path, mode) not in _loaded:
            _loaded[path, mode] = Cassette(path, mode)
        return _loaded[path, mode]


def replaying():
    try:
        cassette = active()
    except ResearchError:
        return False
    return cassette is not None and cassette.mode == "replay"


@contextmanager
def use(path, mode):
    """Record or replay within a block, regardless of the environment."""
    global _override
    previous, _override = _override, Cassette(path, mode)
    try:
        yield _override
    finally:
        _override = previous


def call_model(body, send):
    cassette = active()
    if cassette is None:
        return send()
    key = digest(body)
    if cassette.mode == "replay":
        entry = cassette.replay(key, "model request")
        if "error" in entry:
            raise ResearchError(entry["error"])
        return entry["response"]
    entry = {"kind": "model", "key": key, "purpose": purpose(body), "request": body}
    try:
        response = send()
    except ResearchError as error:
        cassette.record({**entry, "error": str(error)})
        raise
    cassette.record({**entry, "response": response})
    return response


def fetch_page(url, fetch):
    """Fetch an article page through the cassette. Errors replay as OSError."""
    cassette = active()
    if cassette is None:
        return fetch(url)
    key = digest({"fetch": url})
    if cassette.mode == "replay":
        entry = cassette.replay(key, "article fetch")
        if "error" in entry:
            raise OSError(entry["error"])
        return entry["final_url"], base64.b64decode(entry["body"])
    entry = {"kind": "fetch", "key": key, "url": url}
    try:
        final_url, body = fetch(url)
    except (ValueError, OSError, HTTPException) as error:
        cassette.record({**entry, "error": str(error) or type(error).__name__})
        raise
    cassette.record({**entry, "final_url": final_url, "body": base64.b64encode(body).decode("ascii")})
    return final_url, body
