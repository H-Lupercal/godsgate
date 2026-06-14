from __future__ import annotations

import unittest
from unittest.mock import patch

from bioagent.config import RetrievalSettings, Settings
from bioagent.integrations.http_client import is_placeholder_email


class ConfigTests(unittest.TestCase):
    def test_ncbi_api_key_env_override_applies_to_default_settings(self) -> None:
        with patch.dict("os.environ", {"GODSGATE_NCBI_API_KEY": "env-key"}, clear=False):
            settings = Settings.load(None)

        self.assertEqual(settings.retrieval.ncbi_api_key, "env-key")

    def test_empty_ncbi_api_key_env_override_is_ignored(self) -> None:
        with patch.dict("os.environ", {"GODSGATE_NCBI_API_KEY": "   "}, clear=False):
            settings = Settings.load(None)

        self.assertEqual(settings.retrieval.ncbi_api_key, "")

    def test_retrieval_settings_default_ncbi_api_key_is_empty(self) -> None:
        self.assertEqual(RetrievalSettings().ncbi_api_key, "")

    def test_placeholder_email_helper_is_available_to_config_consumers(self) -> None:
        self.assertTrue(is_placeholder_email("you@example.com"))
        self.assertFalse(is_placeholder_email("real.user@uni.edu"))


if __name__ == "__main__":
    unittest.main()
