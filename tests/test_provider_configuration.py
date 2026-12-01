"""Provider configuration should work with standard OpenRouter deployments."""
import os
import unittest
from unittest.mock import patch

from research import client


class ProviderConfigurationTest(unittest.TestCase):
    def test_standard_openrouter_key_enables_agent(self):
        with patch.dict(os.environ, {'OPENROUTER_API_KEY': ' standard-key '}, clear=True):
            self.assertTrue(client.available())
            self.assertEqual(client.api_key(), 'standard-key')

    def test_workspace_key_takes_precedence(self):
        with patch.dict(os.environ, {
            'OPENROUTER_API_KEY': 'standard-key',
            'ALIGNTRACE_OPENROUTER_API_KEY': ' workspace-key ',
        }, clear=True):
            self.assertEqual(client.api_key(), 'workspace-key')

    def test_blank_workspace_key_does_not_mask_standard_key(self):
        with patch.dict(os.environ, {
            'OPENROUTER_API_KEY': 'standard-key',
            'ALIGNTRACE_OPENROUTER_API_KEY': '  ',
        }, clear=True):
            self.assertTrue(client.available())
            self.assertEqual(client.api_key(), 'standard-key')

    def test_missing_key_keeps_agent_unavailable(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertFalse(client.available())

    def test_replay_remains_available_without_key(self):
        with patch.dict(os.environ, {}, clear=True), patch.object(client.cassette, 'replaying', return_value=True):
            self.assertTrue(client.available())
