from __future__ import annotations

from pathlib import Path
import os
import tempfile
import tomllib
import unittest
from unittest.mock import patch

from bioagent.config import DiamondSettings, RetrievalSettings, Settings
from bioagent.environment import EnvironmentFileError, load_environment_file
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

    def test_active_system_config_forces_remote_blast(self) -> None:
        config_path = Path("configs/system.toml")
        raw = tomllib.loads(config_path.read_text(encoding="utf-8"))

        self.assertTrue(raw["blast"]["remote_fallback"])
        self.assertEqual(raw["blast"]["remote_mode"], "always")
        self.assertEqual(raw["blast"]["remote_timeout_seconds"], 900)

        settings = Settings.load(str(config_path))
        self.assertTrue(settings.blast.remote_fallback)
        self.assertEqual(settings.blast.remote_mode, "always")
        self.assertEqual(settings.blast.remote_timeout_seconds, 900)

    def test_diamond_settings_defaults_and_system_config(self) -> None:
        defaults = DiamondSettings()
        self.assertTrue(defaults.enabled)
        self.assertEqual(defaults.diamond_bin, "diamond")
        self.assertEqual(defaults.protein_database, "swissprot")
        self.assertTrue(defaults.prefer_for_protein)

        settings = Settings.load("configs/system.toml")
        self.assertTrue(settings.diamond.enabled)
        self.assertEqual(settings.diamond.protein_database, "swissprot")
        self.assertEqual(settings.diamond.sensitivity, "very-sensitive")

    def test_placeholder_email_helper_is_available_to_config_consumers(self) -> None:
        self.assertTrue(is_placeholder_email("you@example.com"))
        self.assertFalse(is_placeholder_email("real.user@uni.edu"))

    def test_explicit_environment_file_loads_only_names_and_ignores_blank_values(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            path = Path(tempdir) / "credentials.env"
            path.write_text("GODSGATE_NGC_API_KEY='secret-value'\nGODSGATE_NCBI_API_KEY=   \n", encoding="utf-8")
            path.chmod(0o600)
            with patch.dict(os.environ, {}, clear=True):
                loaded = load_environment_file(path)
                self.assertEqual(loaded, ["GODSGATE_NGC_API_KEY"])
                self.assertEqual(os.environ["GODSGATE_NGC_API_KEY"], "secret-value")
                self.assertNotIn("GODSGATE_NCBI_API_KEY", os.environ)
            self.assertNotIn("secret-value", repr(loaded))

    def test_environment_file_rejects_unknown_shell_and_insecure_input(self) -> None:
        cases = [
            "UNRELATED_SECRET=value\n",
            "export GODSGATE_NGC_API_KEY=value\n",
            "GODSGATE_NGC_API_KEY=$(cat /tmp/key)\n",
        ]
        with tempfile.TemporaryDirectory() as tempdir:
            path = Path(tempdir) / "credentials.env"
            for content in cases:
                path.write_text(content, encoding="utf-8")
                path.chmod(0o600)
                with self.assertRaises(EnvironmentFileError):
                    load_environment_file(path)
            path.write_text("GODSGATE_NGC_API_KEY=value\n", encoding="utf-8")
            path.chmod(0o644)
            with self.assertRaises(EnvironmentFileError):
                load_environment_file(path)


if __name__ == "__main__":
    unittest.main()
