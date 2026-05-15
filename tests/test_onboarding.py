from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from bioagent.cli import build_parser
from bioagent.config import Settings
from bioagent.onboarding import doctor_report, initialize_workspace, quickstart_guide


class OnboardingTests(unittest.TestCase):
    def test_init_creates_config_and_directories(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            config_path = Path(tempdir) / "configs" / "system.toml"
            result = initialize_workspace(config_path, agent_name="hermes")

            self.assertTrue(result["created"])
            self.assertTrue(config_path.exists())
            self.assertEqual(result["default_agent"], "hermes")
            self.assertTrue(Path(tempdir, "configs").exists())

    def test_doctor_and_quickstart_return_structured_guidance(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            config_path = Path(tempdir) / "configs" / "system.toml"
            initialize_workspace(config_path)

            doctor = doctor_report(config_path)
            quickstart = quickstart_guide(config_path)

            self.assertIn("environment", doctor)
            self.assertIn("workflow", doctor)
            check_names = {item["name"] for item in doctor["environment"]["checks"]}
            self.assertIn("hermes_inference", check_names)
            self.assertNotIn("ollama", check_names)
            self.assertIn("suggested_commands", quickstart)
            self.assertEqual(quickstart["agent"], "hermes")
            self.assertIn("run", quickstart["suggested_commands"][1])
            self.assertNotIn("--agent openclaw", " ".join(quickstart["suggested_commands"]))

    def test_generated_settings_and_cli_defaults_use_hermes(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            config_path = Path(tempdir) / "configs" / "system.toml"
            initialize_workspace(config_path)

            settings = Settings.load(config_path)
            parser = build_parser()
            args = parser.parse_args(["run", "TP53"])

            self.assertEqual(settings.pipeline.default_agent, "hermes")
            self.assertEqual(settings.hermes.base_url, "http://127.0.0.1:8000")
            self.assertFalse(settings.databases.seed_fallback)
            self.assertTrue(settings.alignment.enabled)
            self.assertEqual(settings.galaxy.base_url, "https://usegalaxy.org")
            self.assertIn("[hermes]", config_path.read_text(encoding="utf-8"))
            self.assertIn("[galaxy]", config_path.read_text(encoding="utf-8"))
            self.assertNotIn("[ollama]", config_path.read_text(encoding="utf-8"))
            self.assertEqual(args.agent, "hermes")


if __name__ == "__main__":
    unittest.main()
