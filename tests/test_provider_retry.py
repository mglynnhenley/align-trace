"""Transient provider failures are retried with backoff inside the live send; everything else fails at once."""
import io
import json
import os
import tempfile
import unittest
import urllib.error
from http.client import IncompleteRead
from pathlib import Path
from unittest.mock import MagicMock, patch

import research.client as client
from research import cassette
from research.errors import ResearchError

BODY = {"input": "Summarize the incident.", "text": {"format": {"type": "text"}}}
REPLY = {"output": [{"type": "message", "content": [{"type": "output_text", "text": "Done."}]}]}


class FakeClock:
    """Stands in for the time module inside research.client: sleeping advances the clock."""

    def __init__(self):
        self.now = 1000.0
        self.sleeps = []

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


def http_error(status):
    return urllib.error.HTTPError(client.RESPONSES, status, "provider status", {}, None)


def truncated_body():
    response = MagicMock()
    response.__enter__.return_value.read.side_effect = IncompleteRead(b'{"output": [')
    return response


def successful_body():
    response = MagicMock()
    response.__enter__.return_value = io.BytesIO(json.dumps(REPLY).encode())
    return response


class ProviderRetryTest(unittest.TestCase):
    def setUp(self):
        self.clock = FakeClock()
        for active in (patch.dict(os.environ, {"ALIGNTRACE_LLM_MODE": "live"}),
                       patch.object(client, "time", self.clock),
                       patch.object(client, "BACKOFF_SECONDS", 1)):
            active.start()
            self.addCleanup(active.stop)

    def provider(self, *outcomes):
        """Patch urlopen to answer with each outcome in turn: a response to return or an exception to raise."""
        urlopen = patch.object(client.urllib.request, "urlopen", side_effect=list(outcomes))
        self.addCleanup(urlopen.stop)
        return urlopen.start()

    def request(self, seconds=180):
        return client.request_response(BODY, self.clock.now + seconds, model="test/model")

    def test_transient_failures_are_retried_with_exponential_backoff(self):
        urlopen = self.provider(truncated_body(), urllib.error.URLError("reset"), http_error(503), successful_body())
        self.assertEqual(self.request(), REPLY)
        self.assertEqual(urlopen.call_count, 4)
        self.assertEqual(self.clock.sleeps, [1, 2, 4])

    def test_rate_limit_is_retried(self):
        self.provider(http_error(429), successful_body())
        self.assertEqual(self.request(), REPLY)
        self.assertEqual(self.clock.sleeps, [1])

    def test_retried_request_bodies_are_byte_identical(self):
        urlopen = self.provider(TimeoutError(), http_error(502), successful_body())
        self.request()
        bodies = [call.args[0].data for call in urlopen.call_args_list]
        self.assertEqual(len(set(bodies)), 1)
        self.assertEqual(json.loads(bodies[0]), client.prepare(BODY, "test/model"))

    def test_persistent_outage_gives_up_after_the_last_attempt(self):
        urlopen = self.provider(*[urllib.error.URLError("down")] * client.MAX_ATTEMPTS)
        with self.assertRaises(client.TransientProviderError) as raised:
            self.request()
        self.assertEqual(urlopen.call_count, client.MAX_ATTEMPTS)
        self.assertEqual(self.clock.sleeps, [1, 2, 4])
        self.assertTrue(client.is_transient_failure(str(raised.exception)))

    def test_client_errors_other_than_rate_limits_are_not_retried(self):
        for status in (400, 401, 402, 403, 404):
            with self.subTest(status=status):
                urlopen = self.provider(http_error(status))
                with self.assertRaises(ResearchError) as raised:
                    self.request()
                self.assertNotIsInstance(raised.exception, client.TransientProviderError)
                self.assertIn(f"HTTP {status}", str(raised.exception))
                self.assertFalse(client.is_transient_failure(str(raised.exception)))
                self.assertEqual(urlopen.call_count, 1)
        self.assertEqual(self.clock.sleeps, [])

    def test_rejected_request_reports_the_providers_reason(self):
        body = io.BytesIO(json.dumps({"error": {"message": "The compiled grammar is too large."}}).encode())
        self.provider(urllib.error.HTTPError(client.RESPONSES, 400, "Bad Request", {}, body))
        with self.assertRaises(ResearchError) as raised:
            self.request()
        self.assertEqual(str(raised.exception), "OpenRouter returned HTTP 400: The compiled grammar is too large.")

    def test_retries_stop_when_the_deadline_leaves_no_time_for_another_attempt(self):
        urlopen = self.provider(*[http_error(500)] * client.MAX_ATTEMPTS)
        with self.assertRaises(client.TransientProviderError):
            self.request(seconds=10)
        self.assertEqual(self.clock.sleeps, [1, 2])
        self.assertEqual([call.kwargs["timeout"] for call in urlopen.call_args_list], [10, 9, 7])

    def test_expired_deadline_sends_nothing(self):
        urlopen = self.provider()
        with self.assertRaisesRegex(ResearchError, "timed out"):
            self.request(seconds=0)
        urlopen.assert_not_called()

    def test_recording_keeps_only_the_final_outcome_and_replays_it(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "calls.jsonl"
            self.provider(truncated_body(), successful_body())
            with cassette.use(path, "record"):
                self.assertEqual(self.request(), REPLY)
            [entry] = [json.loads(line) for line in path.read_text().splitlines()]
            self.assertEqual(entry["response"], REPLY)
            offline = self.provider(AssertionError("Replay must not reach the network."))
            with cassette.use(path, "replay"):
                self.assertEqual(self.request(), REPLY)
            offline.assert_not_called()

    def test_recorded_outage_replays_as_the_same_error(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "calls.jsonl"
            self.provider(*[urllib.error.URLError("down")] * client.MAX_ATTEMPTS)
            with cassette.use(path, "record"), self.assertRaises(ResearchError):
                self.request()
            [entry] = [json.loads(line) for line in path.read_text().splitlines()]
            self.assertEqual(entry["error"], client.UNREACHABLE_MESSAGE)
            with cassette.use(path, "replay"), self.assertRaises(ResearchError) as replayed:
                self.request()
            self.assertTrue(client.is_transient_failure(str(replayed.exception)))


if __name__ == "__main__":
    unittest.main()
