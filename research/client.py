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
MAX_ATTEMPTS = 4
BACKOFF_SECONDS = 1
MIN_ATTEMPT_SECONDS = 5
UNREACHABLE_MESSAGE = "The model provider could not be reached. Try again or use the template."
TRUNCATED_MESSAGE = "The provider returned a truncated response."
TRANSIENT_HTTP_ADVICE = "The provider is busy or unavailable. Try again later."


class TransientProviderError(ResearchError):
    """A provider failure that may clear if the same request is sent again."""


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
    """Send one request. Failures worth repeating raise TransientProviderError."""
    request = urllib.request.Request(RESPONSES, data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
    request.add_unredirected_header("Authorization", "Bearer " + api_key())
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        raise http_error(error.code, provider_message(error)) from None
    except IncompleteRead:
        raise TransientProviderError(TRUNCATED_MESSAGE) from None
    except OSError:
        raise TransientProviderError(UNREACHABLE_MESSAGE) from None
    except ValueError:
        raise ResearchError("The provider returned a response that is not valid JSON.") from None


def provider_message(error):
    """The provider's own explanation of a rejected request, if it gave one (truncated)."""
    try:
        message = json.loads(error.read().decode("utf-8", "replace"))["error"]["message"]
    except (OSError, ValueError, KeyError, TypeError):
        return ""
    return " ".join(str(message).split())[:300]


def http_error(status, detail=""):
    if is_transient_status(status):
        return TransientProviderError(f"OpenRouter returned HTTP {status}. {TRANSIENT_HTTP_ADVICE}")
    if detail:
        return ResearchError(f"OpenRouter returned HTTP {status}: {detail}")
    return ResearchError(f"OpenRouter returned HTTP {status}. Check its key, model access, or credit balance.")


def is_transient_status(status):
    return status == 429 or 500 <= status < 600


def is_transient_failure(message):
    """Whether a recorded error message describes a provider failure that may clear if the request is sent again."""
    return message in (UNREACHABLE_MESSAGE, TRUNCATED_MESSAGE) or message.endswith(TRANSIENT_HTTP_ADVICE)


def send_with_retries(body, deadline):
    """Send `body`, repeating it after transient failures with exponential backoff while the deadline allows."""
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            return send(body, deadline - time.monotonic())
        except TransientProviderError:
            delay = backoff_delay(attempt)
            if attempt == MAX_ATTEMPTS or not time_for_another_attempt(delay, deadline):
                raise
            time.sleep(delay)


def backoff_delay(attempt):
    """Seconds to wait after failed attempt number `attempt` (1, 2, 4, ...)."""
    return BACKOFF_SECONDS * 2 ** (attempt - 1)


def time_for_another_attempt(delay, deadline):
    return time.monotonic() + delay + MIN_ATTEMPT_SECONDS <= deadline


def request_response(body, deadline, model=None):
    """Send one Responses API request, through the active recording if any, and trace it."""
    if deadline <= time.monotonic():
        raise ResearchError("Research timed out. Try fewer sources or use the template.")
    body = prepare(body, model)
    try:
        # Retries happen inside the live send, so a recording keeps only the final outcome.
        response = cassette.call_model(body, lambda: send_with_retries(body, deadline))
    except ResearchError as error:
        provenance.record(body, error=error)
        raise
    provenance.record(body, response)
    return response
