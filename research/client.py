"""Model provider transport. The only module that sends requests to OpenRouter."""

import json
import os
import time
import urllib.error
import urllib.request
from http.client import IncompleteRead

from . import cassette, provenance
from .errors import ResearchError

RESPONSES = "https://openrouter.ai/api/v1/responses"
DEFAULT_MODEL = "anthropic/claude-opus-5.5"


def api_key():
    return (os.environ.get("ALIGNTRACE_OPENROUTER_API_KEY", "").strip()
            or os.environ.get("OPENROUTER_API_KEY", "").strip())


def available():
    return bool(api_key()) or cassette.replaying()


def model_name():
    return os.environ.get("ALIGNTRACE_OPENROUTER_MODEL", DEFAULT_MODEL)


def prepare(body, model=None):
    """Add the model (the configured one unless given) and its fixed parameters to a request body."""
    model = model or model_name()
    body = {"model": model, "store": False, **body}
    if model == DEFAULT_MODEL:
        body["reasoning"] = {"effort": "low"}
    return body


def send(body, timeout):
    request = urllib.request.Request(RESPONSES, data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
    request.add_unredirected_header("Authorization", "Bearer " + api_key())
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        raise ResearchError(f"OpenRouter returned HTTP {error.code}. Check its key, model access, or credit balance.") from None
    except IncompleteRead:
        raise ResearchError("The provider returned a truncated response.") from None
    except (OSError, ValueError):
        raise ResearchError("The model provider could not be reached. Try again or use the template.") from None


def request_response(body, deadline, model=None):
    """Send one Responses API request, through the active recording if any, and trace it."""
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise ResearchError("Research timed out. Try fewer sources or use the template.")
    body = prepare(body, model)
    try:
        response = cassette.call_model(body, lambda: send(body, remaining))
    except ResearchError as error:
        provenance.record(body, error=error)
        raise
    provenance.record(body, response)
    return response
